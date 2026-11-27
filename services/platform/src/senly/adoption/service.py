from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine

from senly.adoption import store
from senly.adoption.models import (
    EXPANSION_DECISION_LABELS,
    AdoptionFailure,
    ExpansionDecision,
    ExpansionReviewInput,
    ExpansionReviewPage,
    ExpansionReviewView,
    RetentionPolicySource,
)
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.contracts.value_models import (
    Adoption,
    AdoptionCohortDefinition,
    AdoptionSummary,
    AdoptionTaskInput,
    AdoptionTaskPage,
    AdoptionTaskRecord,
    AdoptionView,
    CalculationState,
    Decision,
    MeasurementKind,
    State,
    SupportDefinition,
    SupportItemPage,
    SupportItemView,
    SupportRecordInput,
    SupportVerifyInput,
    ValueCheckInput,
    ValueEvidenceItem,
    ValueRecordDefinition,
    ValueRecordPage,
    ValueRecordView,
)
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext

PrincipalName = Callable[[UUID], str | None]
AdoptionHandoverReader = Callable[[TrustedExecutionContext, UUID, UUID], str]


def evidence_texts(items: Sequence[ValueEvidenceItem]) -> list[str]:
    return [item.root for item in items]


class AdoptionService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: PrincipalName | None = None,
        handover_reader: AdoptionHandoverReader | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name
        self.handover_reader = handover_reader

    def _scope(
        self, connection: Connection, context: TrustedExecutionContext
    ) -> dict[str, str]:
        values = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        }
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            values,
        )
        return values

    def _policy(self, context: TrustedExecutionContext) -> Any:
        policy = self.policies.current(context)
        now = datetime.now(UTC)
        if (
            str(policy.environment_id) != str(context.environment_id)
            or str(policy.organization_id) != str(context.organization_id)
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise AdoptionFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: UUID,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: Sequence[str],
        outcome: Outcome = Outcome.Succeeded,
    ) -> None:
        policy = self._policy(context)
        roots = dict.fromkeys([policy.source_ref, *evidence])
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=store.new_id(),
                resource_id=resource_id,
                event_type=event_type,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=datetime.now(UTC),
                object_ref=object_ref,
                object_version=str(object_version),
                outcome=outcome,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _replay(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
    ) -> dict[str, Any] | None:
        row = (
            connection.execute(
                select(store.command).where(
                    store.command.c.environment_id == str(context.environment_id),
                    store.command.c.organization_id == str(context.organization_id),
                    store.command.c.operation == operation,
                    store.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if row["parameter_hash"] != digest:
            raise AdoptionFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: UUID,
        version: int,
        response: dict[str, Any],
    ) -> None:
        connection.execute(
            store.command.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                command_id=str(store.new_id()),
                operation=operation,
                idempotency_key=key,
                parameter_hash=digest,
                resource_id=str(resource_id),
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    @staticmethod
    def _uuid(value: Any) -> UUID:
        return value if isinstance(value, UUID) else UUID(str(value))

    @staticmethod
    def _time(value: Any) -> datetime:
        if not isinstance(value, datetime):
            raise TypeError("时间字段类型无效")
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)

    @staticmethod
    def _cohort_row(
        connection: Connection, context: TrustedExecutionContext, cohort_id: UUID
    ) -> dict[str, Any]:
        row = (
            connection.execute(
                select(store.adoption_cohort).where(
                    store.adoption_cohort.c.environment_id == str(context.environment_id),
                    store.adoption_cohort.c.organization_id == str(context.organization_id),
                    store.adoption_cohort.c.cohort_id == str(cohort_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AdoptionFailure(404, "ADOPTION_COHORT_UNAVAILABLE", "当前范围没有对应采用队列")
        return dict(row)

    def _summary(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        cohort_id: UUID,
        definition: AdoptionCohortDefinition,
    ) -> AdoptionSummary:
        values = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
            "cohort": str(cohort_id),
            "start": definition.start_at,
            "end": definition.end_at,
        }
        row = connection.execute(
            text(
                "SELECT count(*) AS all_tasks,"
                " count(*) FILTER (WHERE eligible) AS eligible,"
                " count(*) FILTER (WHERE entered_ai) AS entered_ai,"
                " count(*) FILTER (WHERE adoption = :original) AS adopted_original,"
                " count(*) FILTER (WHERE adoption = :modified) AS adopted_modified,"
                " count(*) FILTER (WHERE adoption IN (:original, :modified) AND business_complete)"
                " AS adopted_completed,"
                " count(*) FILTER (WHERE business_complete) AS completed,"
                " count(*) FILTER (WHERE quality_accepted) AS quality_accepted,"
                " count(*) FILTER (WHERE adoption = :unused) AS unused,"
                " count(*) FILTER (WHERE adoption = :abandoned) AS abandoned,"
                " count(*) FILTER (WHERE adoption = :refused) AS refused,"
                " count(*) FILTER (WHERE adoption = :assisted) AS assisted "
                "FROM (SELECT DISTINCT ON (business_key) eligible, entered_ai, adoption,"
                " business_complete, quality_accepted FROM adoption.adoption_task"
                " WHERE environment_id = :environment AND organization_id = :organization"
                " AND task_cohort_id = :cohort AND occurred_at BETWEEN :start AND :end"
                " ORDER BY business_key, occurred_at DESC) AS latest"
            ),
            {
                **values,
                "original": Adoption.ORIGINAL.value,
                "modified": Adoption.MODIFIED.value,
                "unused": Adoption.UNUSED.value,
                "abandoned": Adoption.ABANDONED.value,
                "refused": Adoption.REFUSED.value,
                "assisted": Adoption.ASSISTED.value,
            },
        ).mappings().one()
        return AdoptionSummary(
            task_set_snapshot_ref=definition.task_set_snapshot_ref,
            all_tasks=str(row["all_tasks"]),
            eligible=str(row["eligible"]),
            entered_ai=str(row["entered_ai"]),
            adopted_original=str(row["adopted_original"]),
            adopted_modified=str(row["adopted_modified"]),
            adopted_completed=str(row["adopted_completed"]),
            completed=str(row["completed"]),
            quality_accepted=str(row["quality_accepted"]),
            unused=str(row["unused"]),
            abandoned=str(row["abandoned"]),
            refused=str(row["refused"]),
            assisted=str(row["assisted"]),
            cancelled=None,
            failed=None,
            waiting=None,
            timed_out=None,
            unknown=None,
            metric_result_ref=None,
        )

    def _cohort_view(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        row: dict[str, Any],
    ) -> AdoptionView:
        cohort_id = UUID(row["cohort_id"])
        definition = AdoptionCohortDefinition(
            name=row["name"],
            scope_ref=UUID(row["scope_ref"]),
            use_case_id=UUID(row["use_case_id"]) if row["use_case_id"] else None,
            start_at=row["start_at"],
            end_at=row["end_at"],
            task_set_snapshot_ref=UUID(row["task_set_snapshot_ref"]),
            eligibility_rule_version=UUID(row["eligibility_rule_version"]),
            baseline_ref=UUID(row["baseline_ref"]) if row["baseline_ref"] else None,
            comparison_ref=UUID(row["comparison_ref"]) if row["comparison_ref"] else None,
            measurement_policy_ref=UUID(row["measurement_policy_ref"]),
        )
        return AdoptionView(
            environment_id=context.environment_id,
            organization_id=context.organization_id,
            resource_id=cohort_id,
            version=str(row["version"]),
            created_by=UUID(row["created_by"]),
            created_at=row["created_at"],
            definition=definition,
            summary=self._summary(connection, context, cohort_id, definition),
            verification_ref=UUID(row["verification_ref"]) if row["verification_ref"] else None,
            business_confirmation_ref=(
                UUID(row["business_confirmation_ref"])
                if row["business_confirmation_ref"]
                else None
            ),
        )

    def _require_version(self, row: dict[str, Any], expected: str) -> None:
        if str(row["version"]) != expected:
            raise AdoptionFailure(
                409, "VERSION_CONFLICT", "当前记录版本已经变化，请读取后重试"
            )

    # ── adoption cohort ──────────────────────────────────────────────

    def create_cohort(
        self,
        context: TrustedExecutionContext,
        body: AdoptionCohortDefinition,
        key: str,
    ) -> AdoptionView:
        digest = parameter_digest(body.model_dump(mode="json"))
        now = datetime.now(UTC)
        cohort_id = store.new_id()
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "adoption.create", key, digest)
            if replay is not None:
                return AdoptionView.model_validate(replay)
            evidence = [body.task_set_snapshot_ref.hex, body.eligibility_rule_version.hex]
            if self.handover_reader is not None and body.use_case_id is not None:
                evidence.append(self.handover_reader(context, body.use_case_id, body.scope_ref))
            connection.execute(
                store.adoption_cohort.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    cohort_id=str(cohort_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    name=body.name,
                    scope_ref=str(body.scope_ref),
                    use_case_id=str(body.use_case_id) if body.use_case_id else None,
                    start_at=body.start_at,
                    end_at=body.end_at,
                    task_set_snapshot_ref=str(body.task_set_snapshot_ref),
                    eligibility_rule_version=str(body.eligibility_rule_version),
                    baseline_ref=str(body.baseline_ref) if body.baseline_ref else None,
                    comparison_ref=str(body.comparison_ref) if body.comparison_ref else None,
                    measurement_policy_ref=str(body.measurement_policy_ref),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=cohort_id,
                event_type="adoption.cohort_created",
                object_ref=str(cohort_id),
                object_version=1,
                evidence=evidence,
            )
            row = self._cohort_row(connection, context, cohort_id)
            view = self._cohort_view(connection, context, row)
            self._remember(
                connection,
                context,
                operation="adoption.create",
                key=key,
                digest=digest,
                resource_id=cohort_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_cohorts(
        self,
        context: TrustedExecutionContext,
        *,
        search: str | None,
        offset: int,
        limit: int,
    ) -> list[AdoptionView]:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = (
                select(store.adoption_cohort)
                .where(
                    store.adoption_cohort.c.environment_id == str(context.environment_id),
                    store.adoption_cohort.c.organization_id == str(context.organization_id),
                )
                .order_by(store.adoption_cohort.c.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
            if search:
                statement = statement.where(
                    store.adoption_cohort.c.name.ilike(f"%{search}%")
                )
            rows = connection.execute(statement).mappings().all()
            return [self._cohort_view(connection, context, dict(row)) for row in rows]

    def get_cohort(
        self, context: TrustedExecutionContext, cohort_id: UUID
    ) -> AdoptionView:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            return self._cohort_view(
                connection, context, self._cohort_row(connection, context, cohort_id)
            )

    def record_task(
        self,
        context: TrustedExecutionContext,
        cohort_id: UUID,
        body: AdoptionTaskInput,
        key: str,
    ) -> AdoptionView:
        if body.entered_ai and not body.eligible:
            raise AdoptionFailure(422, "TASK_ELIGIBILITY_CONFLICT", "进入AI的任务必须符合准入")
        if body.entered_ai and body.run_id is None:
            raise AdoptionFailure(422, "TASK_RUN_REQUIRED", "进入AI的任务必须关联Run")
        if body.adoption in (Adoption.ORIGINAL, Adoption.MODIFIED) and not body.entered_ai:
            raise AdoptionFailure(422, "TASK_ADOPTION_CONFLICT", "采用结果必须来自进入AI的任务")
        if body.quality_accepted and not body.business_complete:
            raise AdoptionFailure(422, "TASK_QUALITY_CONFLICT", "质量认可要求业务已完成")
        digest = parameter_digest(
            {**body.model_dump(mode="json"), "cohort_id": str(cohort_id)}
        )
        now = datetime.now(UTC)
        record_id = store.new_id()
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "adoption.record", key, digest)
            if replay is not None:
                return AdoptionView.model_validate(replay)
            row = self._cohort_row(connection, context, cohort_id)
            self._require_version(row, body.expected_version)
            if not self._time(row["start_at"]) <= body.occurred_at <= self._time(row["end_at"]):
                raise AdoptionFailure(
                    422, "TASK_OUTSIDE_OBSERVATION_WINDOW", "任务发生时间超出队列的观察窗口"
                )
            connection.execute(
                store.adoption_task.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    record_id=str(record_id),
                    task_cohort_id=str(cohort_id),
                    recorded_by=str(context.executor_id),
                    recorded_at=now,
                    business_key=body.business_key,
                    source_task_ref=body.source_task_ref,
                    run_id=str(body.run_id) if body.run_id else None,
                    eligible=body.eligible,
                    entered_ai=body.entered_ai,
                    adoption=body.adoption.value,
                    business_complete=body.business_complete,
                    quality_accepted=body.quality_accepted,
                    reason=body.reason,
                    evidence_refs=evidence_texts(body.evidence_refs),
                    occurred_at=body.occurred_at,
                    supersedes_record_id=(
                        str(body.supersedes_record_id) if body.supersedes_record_id else None
                    ),
                )
            )
            next_version = int(row["version"]) + 1
            connection.execute(
                store.adoption_cohort.update()
                .where(
                    store.adoption_cohort.c.environment_id == str(context.environment_id),
                    store.adoption_cohort.c.organization_id == str(context.organization_id),
                    store.adoption_cohort.c.cohort_id == str(cohort_id),
                )
                .values(version=next_version, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=cohort_id,
                event_type="adoption.task_recorded",
                object_ref=f"{cohort_id}:{body.business_key}",
                object_version=next_version,
                evidence=[body.source_task_ref, *evidence_texts(body.evidence_refs)],
            )
            refreshed = self._cohort_row(connection, context, cohort_id)
            view = self._cohort_view(connection, context, refreshed)
            self._remember(
                connection,
                context,
                operation="adoption.record",
                key=key,
                digest=digest,
                resource_id=cohort_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def verify_cohort(
        self,
        context: TrustedExecutionContext,
        cohort_id: UUID,
        body: ValueCheckInput,
        key: str,
    ) -> AdoptionView:
        digest = parameter_digest(
            {**body.model_dump(mode="json"), "cohort_id": str(cohort_id)}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "adoption.verify", key, digest)
            if replay is not None:
                return AdoptionView.model_validate(replay)
            row = self._cohort_row(connection, context, cohort_id)
            self._require_version(row, body.expected_version)
            next_version = int(row["version"]) + 1
            connection.execute(
                store.adoption_cohort.update()
                .where(
                    store.adoption_cohort.c.environment_id == str(context.environment_id),
                    store.adoption_cohort.c.organization_id == str(context.organization_id),
                    store.adoption_cohort.c.cohort_id == str(cohort_id),
                )
                .values(
                    verification_ref=str(body.snapshot_ref),
                    version=next_version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=cohort_id,
                event_type="adoption.verified",
                object_ref=f"{cohort_id}:{body.decision.value}",
                object_version=next_version,
                evidence=[body.snapshot_ref.hex, *evidence_texts(body.evidence_refs)],
            )
            refreshed = self._cohort_row(connection, context, cohort_id)
            view = self._cohort_view(connection, context, refreshed)
            self._remember(
                connection,
                context,
                operation="adoption.verify",
                key=key,
                digest=digest,
                resource_id=cohort_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def confirm_cohort(
        self,
        context: TrustedExecutionContext,
        cohort_id: UUID,
        body: ValueCheckInput,
        key: str,
    ) -> AdoptionView:
        digest = parameter_digest(
            {**body.model_dump(mode="json"), "cohort_id": str(cohort_id)}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "adoption.confirm", key, digest)
            if replay is not None:
                return AdoptionView.model_validate(replay)
            row = self._cohort_row(connection, context, cohort_id)
            self._require_version(row, body.expected_version)
            next_version = int(row["version"]) + 1
            connection.execute(
                store.adoption_cohort.update()
                .where(
                    store.adoption_cohort.c.environment_id == str(context.environment_id),
                    store.adoption_cohort.c.organization_id == str(context.organization_id),
                    store.adoption_cohort.c.cohort_id == str(cohort_id),
                )
                .values(
                    business_confirmation_ref=str(body.snapshot_ref),
                    version=next_version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=cohort_id,
                event_type="adoption.confirmed",
                object_ref=f"{cohort_id}:{body.decision.value}",
                object_version=next_version,
                evidence=[body.snapshot_ref.hex, *evidence_texts(body.evidence_refs)],
            )
            refreshed = self._cohort_row(connection, context, cohort_id)
            view = self._cohort_view(connection, context, refreshed)
            self._remember(
                connection,
                context,
                operation="adoption.confirm",
                key=key,
                digest=digest,
                resource_id=cohort_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_tasks(
        self,
        context: TrustedExecutionContext,
        cohort_id: UUID,
        *,
        entered_ai: bool | None,
        eligible: bool | None,
        adoption: Adoption | None,
        business_complete: bool | None,
        quality_accepted: bool | None,
        search: str | None,
        offset: int,
        limit: int,
    ) -> AdoptionTaskPage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            cohort = self._cohort_row(connection, context, cohort_id)
            statement = (
                select(store.adoption_task)
                .where(
                    store.adoption_task.c.environment_id == str(context.environment_id),
                    store.adoption_task.c.organization_id == str(context.organization_id),
                    store.adoption_task.c.task_cohort_id == str(cohort_id),
                    store.adoption_task.c.occurred_at.between(cohort["start_at"], cohort["end_at"]),
                )
                .order_by(store.adoption_task.c.occurred_at.desc())
                .offset(offset)
                .limit(limit)
            )
            if entered_ai is not None:
                statement = statement.where(store.adoption_task.c.entered_ai == entered_ai)
            if eligible is not None:
                statement = statement.where(store.adoption_task.c.eligible == eligible)
            if adoption is not None:
                statement = statement.where(store.adoption_task.c.adoption == adoption.value)
            if business_complete is not None:
                statement = statement.where(
                    store.adoption_task.c.business_complete == business_complete
                )
            if quality_accepted is not None:
                statement = statement.where(
                    store.adoption_task.c.quality_accepted == quality_accepted
                )
            if search:
                statement = statement.where(
                    store.adoption_task.c.business_key.ilike(f"%{search}%")
                )
            rows = connection.execute(statement).mappings().all()
            items = [
                AdoptionTaskRecord(
                    record_id=UUID(row["record_id"]),
                    task_cohort_id=UUID(row["task_cohort_id"]),
                    recorded_by=UUID(row["recorded_by"]),
                    recorded_at=row["recorded_at"],
                    observation=AdoptionTaskInput(
                        expected_version="1",
                        business_key=row["business_key"],
                        source_task_ref=row["source_task_ref"],
                        run_id=UUID(row["run_id"]) if row["run_id"] else None,
                        eligible=row["eligible"],
                        entered_ai=row["entered_ai"],
                        adoption=Adoption(row["adoption"]),
                        business_complete=row["business_complete"],
                        quality_accepted=row["quality_accepted"],
                        reason=row["reason"],
                        evidence_refs=row["evidence_refs"],
                        occurred_at=row["occurred_at"],
                        supersedes_record_id=(
                            UUID(row["supersedes_record_id"])
                            if row["supersedes_record_id"]
                            else None
                        ),
                    ),
                )
                for row in rows
            ]
            next_cursor = str(offset + limit) if len(items) == limit else None
            return AdoptionTaskPage(
                items=items,
                next_cursor=next_cursor,
                as_of=datetime.now(UTC),
            )

    # ── value records ────────────────────────────────────────────────

    def _value_row(
        self, connection: Connection, context: TrustedExecutionContext, record_id: UUID
    ) -> dict[str, Any]:
        row = (
            connection.execute(
                select(store.value_record).where(
                    store.value_record.c.environment_id == str(context.environment_id),
                    store.value_record.c.organization_id == str(context.organization_id),
                    store.value_record.c.value_record_id == str(record_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AdoptionFailure(404, "VALUE_RECORD_UNAVAILABLE", "当前范围没有对应价值记录")
        return dict(row)

    def _value_view(self, row: dict[str, Any]) -> ValueRecordView:
        definition = ValueRecordDefinition(
            task_cohort_id=UUID(row["task_cohort_id"]),
            scope_ref=UUID(row["scope_ref"]),
            start_at=row["start_at"],
            end_at=row["end_at"],
            measurement_policy_ref=UUID(row["measurement_policy_ref"]),
            baseline_ref=UUID(row["baseline_ref"]) if row["baseline_ref"] else None,
            comparison_ref=UUID(row["comparison_ref"]) if row["comparison_ref"] else None,
            full_time_ref=UUID(row["full_time_ref"]) if row["full_time_ref"] else None,
            cost_ref=UUID(row["cost_ref"]) if row["cost_ref"] else None,
            cash_benefit_ref=UUID(row["cash_benefit_ref"]) if row["cash_benefit_ref"] else None,
            released_hours_ref=(
                UUID(row["released_hours_ref"]) if row["released_hours_ref"] else None
            ),
            working_capital_ref=(
                UUID(row["working_capital_ref"]) if row["working_capital_ref"] else None
            ),
            incremental_revenue_ref=(
                UUID(row["incremental_revenue_ref"])
                if row["incremental_revenue_ref"]
                else None
            ),
            profit_contribution_ref=(
                UUID(row["profit_contribution_ref"])
                if row["profit_contribution_ref"]
                else None
            ),
            allocation_policy_ref=UUID(row["allocation_policy_ref"]),
            attribution_limits=row["attribution_limits"],
            measurement_kind=MeasurementKind(row["measurement_kind"]),
            assumptions_ref=UUID(row["assumptions_ref"]) if row["assumptions_ref"] else None,
        )
        return ValueRecordView(
            environment_id=UUID(row["environment_id"]),
            organization_id=UUID(row["organization_id"]),
            resource_id=UUID(row["value_record_id"]),
            version=str(row["version"]),
            created_by=UUID(row["created_by"]),
            created_at=row["created_at"],
            definition=definition,
            calculation_state=CalculationState(row["calculation_state"]),
            calculation_result_ref=(
                UUID(row["calculation_result_ref"]) if row["calculation_result_ref"] else None
            ),
            verification_ref=UUID(row["verification_ref"]) if row["verification_ref"] else None,
            finance_decision_ref=(
                UUID(row["finance_decision_ref"]) if row["finance_decision_ref"] else None
            ),
            confirmed_by=UUID(row["confirmed_by"]) if row["confirmed_by"] else None,
            confirmed_at=row["confirmed_at"],
        )

    def create_value_record(
        self,
        context: TrustedExecutionContext,
        body: ValueRecordDefinition,
        key: str,
    ) -> ValueRecordView:
        digest = parameter_digest(body.model_dump(mode="json"))
        now = datetime.now(UTC)
        record_id = store.new_id()
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "value_record.create", key, digest)
            if replay is not None:
                return ValueRecordView.model_validate(replay)
            connection.execute(
                store.value_record.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    value_record_id=str(record_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    task_cohort_id=str(body.task_cohort_id),
                    scope_ref=str(body.scope_ref),
                    start_at=body.start_at,
                    end_at=body.end_at,
                    measurement_policy_ref=str(body.measurement_policy_ref),
                    baseline_ref=str(body.baseline_ref) if body.baseline_ref else None,
                    comparison_ref=str(body.comparison_ref) if body.comparison_ref else None,
                    full_time_ref=str(body.full_time_ref) if body.full_time_ref else None,
                    cost_ref=str(body.cost_ref) if body.cost_ref else None,
                    cash_benefit_ref=(
                        str(body.cash_benefit_ref) if body.cash_benefit_ref else None
                    ),
                    released_hours_ref=(
                        str(body.released_hours_ref) if body.released_hours_ref else None
                    ),
                    working_capital_ref=(
                        str(body.working_capital_ref) if body.working_capital_ref else None
                    ),
                    incremental_revenue_ref=(
                        str(body.incremental_revenue_ref)
                        if body.incremental_revenue_ref
                        else None
                    ),
                    profit_contribution_ref=(
                        str(body.profit_contribution_ref)
                        if body.profit_contribution_ref
                        else None
                    ),
                    allocation_policy_ref=str(body.allocation_policy_ref),
                    attribution_limits=body.attribution_limits,
                    measurement_kind=body.measurement_kind.value,
                    assumptions_ref=str(body.assumptions_ref) if body.assumptions_ref else None,
                    calculation_state=CalculationState.INSUFFICIENT_EVIDENCE.value,
                    evidence_refs=[],
                )
            )
            self._audit(
                connection,
                context,
                resource_id=record_id,
                event_type="value_record.created",
                object_ref=str(record_id),
                object_version=1,
                evidence=[body.task_cohort_id.hex, body.scope_ref.hex],
            )
            view = self._value_view(self._value_row(connection, context, record_id))
            self._remember(
                connection,
                context,
                operation="value_record.create",
                key=key,
                digest=digest,
                resource_id=record_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_value_records(
        self,
        context: TrustedExecutionContext,
        *,
        task_cohort_id: UUID | None,
        offset: int,
        limit: int,
    ) -> ValueRecordPage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = (
                select(store.value_record)
                .where(
                    store.value_record.c.environment_id == str(context.environment_id),
                    store.value_record.c.organization_id == str(context.organization_id),
                )
                .order_by(store.value_record.c.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
            if task_cohort_id is not None:
                statement = statement.where(
                    store.value_record.c.task_cohort_id == str(task_cohort_id)
                )
            rows = connection.execute(statement).mappings().all()
            items = [self._value_view(dict(row)) for row in rows]
            return ValueRecordPage(
                items=items,
                next_cursor=str(offset + limit) if len(items) == limit else None,
                as_of=datetime.now(UTC),
            )

    def get_value_record(
        self, context: TrustedExecutionContext, record_id: UUID
    ) -> ValueRecordView:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            return self._value_view(self._value_row(connection, context, record_id))

    def verify_value_record(
        self,
        context: TrustedExecutionContext,
        record_id: UUID,
        body: ValueCheckInput,
        key: str,
    ) -> ValueRecordView:
        digest = parameter_digest(
            {**body.model_dump(mode="json"), "record_id": str(record_id)}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "value_record.verify", key, digest)
            if replay is not None:
                return ValueRecordView.model_validate(replay)
            row = self._value_row(connection, context, record_id)
            self._require_version(row, body.expected_version)
            next_version = int(row["version"]) + 1
            connection.execute(
                store.value_record.update()
                .where(
                    store.value_record.c.environment_id == str(context.environment_id),
                    store.value_record.c.organization_id == str(context.organization_id),
                    store.value_record.c.value_record_id == str(record_id),
                )
                .values(
                    verification_ref=str(body.snapshot_ref),
                    calculation_state=CalculationState.OBSERVED.value,
                    version=next_version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=record_id,
                event_type="value_record.verified",
                object_ref=f"{record_id}:{body.decision.value}",
                object_version=next_version,
                evidence=[body.snapshot_ref.hex, *evidence_texts(body.evidence_refs)],
            )
            view = self._value_view(self._value_row(connection, context, record_id))
            self._remember(
                connection,
                context,
                operation="value_record.verify",
                key=key,
                digest=digest,
                resource_id=record_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def confirm_value_record(
        self,
        context: TrustedExecutionContext,
        record_id: UUID,
        body: ValueCheckInput,
        key: str,
    ) -> ValueRecordView:
        digest = parameter_digest(
            {**body.model_dump(mode="json"), "record_id": str(record_id)}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "value_record.confirm", key, digest)
            if replay is not None:
                return ValueRecordView.model_validate(replay)
            row = self._value_row(connection, context, record_id)
            self._require_version(row, body.expected_version)
            next_version = int(row["version"]) + 1
            if body.decision == Decision.CONFIRM:
                if (
                    row["measurement_kind"] != MeasurementKind.ACTUAL.value
                    or not row["baseline_ref"]
                    or not row["comparison_ref"]
                    or not row["full_time_ref"]
                    or not row["cost_ref"]
                    or not row["verification_ref"]
                ):
                    raise AdoptionFailure(
                        422, "VALUE_CONFIRM_INCOMPLETE", "完整成本与基线依据不足，不能确认价值"
                    )
                state = CalculationState.CONFIRMED.value
            elif body.decision == Decision.REJECT:
                state = CalculationState.REJECTED.value
            else:
                state = CalculationState.OBSERVED.value
            connection.execute(
                store.value_record.update()
                .where(
                    store.value_record.c.environment_id == str(context.environment_id),
                    store.value_record.c.organization_id == str(context.organization_id),
                    store.value_record.c.value_record_id == str(record_id),
                )
                .values(
                    finance_decision_ref=str(body.snapshot_ref),
                    confirmed_by=(
                        str(context.executor_id)
                        if body.decision == Decision.CONFIRM
                        else None
                    ),
                    confirmed_at=now if body.decision == Decision.CONFIRM else None,
                    calculation_result_ref=(
                        str(body.snapshot_ref)
                        if body.decision == Decision.CONFIRM
                        else None
                    ),
                    calculation_state=state,
                    version=next_version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=record_id,
                event_type="value_record.finance_confirmed",
                object_ref=f"{record_id}:{body.decision.value}",
                object_version=next_version,
                evidence=[body.snapshot_ref.hex, *evidence_texts(body.evidence_refs)],
            )
            view = self._value_view(self._value_row(connection, context, record_id))
            self._remember(
                connection,
                context,
                operation="value_record.confirm",
                key=key,
                digest=digest,
                resource_id=record_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    # ── support items ────────────────────────────────────────────────

    def _support_row(
        self, connection: Connection, context: TrustedExecutionContext, item_id: UUID
    ) -> dict[str, Any]:
        row = (
            connection.execute(
                select(store.support_item).where(
                    store.support_item.c.environment_id == str(context.environment_id),
                    store.support_item.c.organization_id == str(context.organization_id),
                    store.support_item.c.support_item_id == str(item_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AdoptionFailure(404, "SUPPORT_ITEM_UNAVAILABLE", "当前范围没有对应支持事项")
        return dict(row)

    def _support_view(self, row: dict[str, Any]) -> SupportItemView:
        definition = SupportDefinition(
            category=row["category"],
            description=row["description"],
            scope_ref=UUID(row["scope_ref"]),
            run_id=UUID(row["run_id"]) if row["run_id"] else None,
            device_id=UUID(row["device_id"]) if row["device_id"] else None,
            task_cohort_id=UUID(row["task_cohort_id"]) if row["task_cohort_id"] else None,
            evidence_permission_ref=(
                UUID(row["evidence_permission_ref"]) if row["evidence_permission_ref"] else None
            ),
            contact_ref=UUID(row["contact_ref"]),
        )
        return SupportItemView(
            environment_id=UUID(row["environment_id"]),
            organization_id=UUID(row["organization_id"]),
            resource_id=UUID(row["support_item_id"]),
            version=str(row["version"]),
            created_by=UUID(row["created_by"]),
            created_at=row["created_at"],
            definition=definition,
            requester_id=UUID(row["requester_id"]),
            owner_id=UUID(row["owner_id"]) if row["owner_id"] else None,
            state=State(row["state"]),
            resolution_ref=UUID(row["resolution_ref"]) if row["resolution_ref"] else None,
            asset_version_ref=(
                UUID(row["asset_version_ref"]) if row["asset_version_ref"] else None
            ),
            support_effort_ref=(
                UUID(row["support_effort_ref"]) if row["support_effort_ref"] else None
            ),
            notification_ref=(
                UUID(row["notification_ref"]) if row["notification_ref"] else None
            ),
            verification_ref=UUID(row["verification_ref"]) if row["verification_ref"] else None,
            confirmation_ref=(
                UUID(row["confirmation_ref"]) if row["confirmation_ref"] else None
            ),
            confirmed_by=UUID(row["confirmed_by"]) if row["confirmed_by"] else None,
        )

    def create_support_item(
        self,
        context: TrustedExecutionContext,
        body: SupportDefinition,
        key: str,
    ) -> SupportItemView:
        digest = parameter_digest(body.model_dump(mode="json"))
        now = datetime.now(UTC)
        item_id = store.new_id()
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "support_item.create", key, digest)
            if replay is not None:
                return SupportItemView.model_validate(replay)
            connection.execute(
                store.support_item.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    support_item_id=str(item_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    category=body.category.value,
                    description=body.description,
                    scope_ref=str(body.scope_ref),
                    run_id=str(body.run_id) if body.run_id else None,
                    device_id=str(body.device_id) if body.device_id else None,
                    task_cohort_id=str(body.task_cohort_id) if body.task_cohort_id else None,
                    evidence_permission_ref=(
                        str(body.evidence_permission_ref)
                        if body.evidence_permission_ref
                        else None
                    ),
                    contact_ref=str(body.contact_ref),
                    requester_id=str(context.executor_id),
                    state=State.Open.value,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=item_id,
                event_type="support_item.created",
                object_ref=str(item_id),
                object_version=1,
                evidence=[body.scope_ref.hex],
            )
            view = self._support_view(self._support_row(connection, context, item_id))
            self._remember(
                connection,
                context,
                operation="support_item.create",
                key=key,
                digest=digest,
                resource_id=item_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_support_items(
        self,
        context: TrustedExecutionContext,
        *,
        run_id: UUID | None,
        device_id: UUID | None,
        offset: int,
        limit: int,
    ) -> SupportItemPage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = (
                select(store.support_item)
                .where(
                    store.support_item.c.environment_id == str(context.environment_id),
                    store.support_item.c.organization_id == str(context.organization_id),
                )
                .order_by(store.support_item.c.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
            if run_id is not None:
                statement = statement.where(store.support_item.c.run_id == str(run_id))
            if device_id is not None:
                statement = statement.where(store.support_item.c.device_id == str(device_id))
            rows = connection.execute(statement).mappings().all()
            items = [self._support_view(dict(row)) for row in rows]
            return SupportItemPage(
                items=items,
                next_cursor=str(offset + limit) if len(items) == limit else None,
                as_of=datetime.now(UTC),
            )

    def get_support_item(
        self, context: TrustedExecutionContext, item_id: UUID
    ) -> SupportItemView:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            return self._support_view(self._support_row(connection, context, item_id))

    def record_support_item(
        self,
        context: TrustedExecutionContext,
        item_id: UUID,
        body: SupportRecordInput,
        key: str,
    ) -> SupportItemView:
        digest = parameter_digest(
            {**body.model_dump(mode="json"), "item_id": str(item_id)}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "support_item.record", key, digest)
            if replay is not None:
                return SupportItemView.model_validate(replay)
            row = self._support_row(connection, context, item_id)
            self._require_version(row, body.expected_version)
            next_version = int(row["version"]) + 1
            connection.execute(
                store.support_item.update()
                .where(
                    store.support_item.c.environment_id == str(context.environment_id),
                    store.support_item.c.organization_id == str(context.organization_id),
                    store.support_item.c.support_item_id == str(item_id),
                )
                .values(
                    owner_id=str(body.owner_id),
                    asset_version_ref=str(body.asset_version_ref),
                    resolution_ref=str(body.resolution_ref),
                    support_effort_ref=str(body.support_effort_ref),
                    notification_ref=str(body.notification_ref),
                    state=State.Resolved.value,
                    version=next_version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=item_id,
                event_type="support_item.resolved",
                object_ref=str(item_id),
                object_version=next_version,
                evidence=evidence_texts(body.evidence_refs),
            )
            view = self._support_view(self._support_row(connection, context, item_id))
            self._remember(
                connection,
                context,
                operation="support_item.record",
                key=key,
                digest=digest,
                resource_id=item_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def verify_support_item(
        self,
        context: TrustedExecutionContext,
        item_id: UUID,
        body: SupportVerifyInput,
        key: str,
    ) -> SupportItemView:
        digest = parameter_digest(
            {**body.model_dump(mode="json"), "item_id": str(item_id)}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "support_item.verify", key, digest)
            if replay is not None:
                return SupportItemView.model_validate(replay)
            row = self._support_row(connection, context, item_id)
            self._require_version(row, body.expected_version)
            next_version = int(row["version"]) + 1
            state = State.Verified if body.decision.value == "PASSED" else State.VerificationFailed
            connection.execute(
                store.support_item.update()
                .where(
                    store.support_item.c.environment_id == str(context.environment_id),
                    store.support_item.c.organization_id == str(context.organization_id),
                    store.support_item.c.support_item_id == str(item_id),
                )
                .values(
                    verification_ref=str(body.run_id),
                    state=state.value,
                    version=next_version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=item_id,
                event_type="support_item.verified",
                object_ref=f"{item_id}:{body.decision.value}",
                object_version=next_version,
                evidence=evidence_texts(body.evidence_refs),
            )
            view = self._support_view(self._support_row(connection, context, item_id))
            self._remember(
                connection,
                context,
                operation="support_item.verify",
                key=key,
                digest=digest,
                resource_id=item_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def confirm_support_item(
        self,
        context: TrustedExecutionContext,
        item_id: UUID,
        body: ValueCheckInput,
        key: str,
    ) -> SupportItemView:
        digest = parameter_digest(
            {**body.model_dump(mode="json"), "item_id": str(item_id)}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "support_item.confirm", key, digest)
            if replay is not None:
                return SupportItemView.model_validate(replay)
            row = self._support_row(connection, context, item_id)
            self._require_version(row, body.expected_version)
            next_version = int(row["version"]) + 1
            if body.decision == Decision.CONFIRM:
                if row["state"] != State.Verified.value:
                    raise AdoptionFailure(
                        422, "SUPPORT_CONFIRM_INCOMPLETE", "支持事项未复验通过，不能关闭"
                    )
                state = State.Closed
                confirmed_by = context.executor_id
            else:
                state = State.Verified
                confirmed_by = None
            connection.execute(
                store.support_item.update()
                .where(
                    store.support_item.c.environment_id == str(context.environment_id),
                    store.support_item.c.organization_id == str(context.organization_id),
                    store.support_item.c.support_item_id == str(item_id),
                )
                .values(
                    confirmation_ref=str(body.snapshot_ref),
                    confirmed_by=str(confirmed_by) if confirmed_by else None,
                    state=state.value,
                    version=next_version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=item_id,
                event_type="support_item.confirmed",
                object_ref=f"{item_id}:{body.decision.value}",
                object_version=next_version,
                evidence=[body.snapshot_ref.hex, *evidence_texts(body.evidence_refs)],
            )
            view = self._support_view(self._support_row(connection, context, item_id))
            self._remember(
                connection,
                context,
                operation="support_item.confirm",
                key=key,
                digest=digest,
                resource_id=item_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    # ── expansion reviews ────────────────────────────────────────────

    def create_expansion_review(
        self,
        context: TrustedExecutionContext,
        body: ExpansionReviewInput,
        key: str,
    ) -> ExpansionReviewView:
        if not body.confirmed:
            raise AdoptionFailure(
                422, "EXPANSION_CHECK_REQUIRED", "未核对当前对象、范围与材料版本"
            )
        digest = parameter_digest(body.model_dump(mode="json"))
        now = datetime.now(UTC)
        review_id = store.new_id()
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay = self._replay(
                connection, context, "expansion_review.create", key, digest
            )
            if replay is not None:
                return ExpansionReviewView.model_validate(replay)
            connection.execute(
                store.expansion_review.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    expansion_review_id=str(review_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    scene_id=str(body.scene_id) if body.scene_id else None,
                    new_scope=body.new_scope,
                    differences=body.differences,
                    tests_and_receivers=body.tests_and_receivers,
                    budget=body.budget,
                    evidence_refs=body.evidence_refs,
                    reason=body.reason,
                    decision=body.decision.value,
                    confirmed=body.confirmed,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=review_id,
                event_type="expansion_review.recorded",
                object_ref=f"{review_id}:{body.decision.value}",
                object_version=1,
                evidence=[*body.evidence_refs],
            )
            row = connection.execute(
                select(store.expansion_review).where(
                    store.expansion_review.c.environment_id == str(context.environment_id),
                    store.expansion_review.c.organization_id == str(context.organization_id),
                    store.expansion_review.c.expansion_review_id == str(review_id),
                )
            ).mappings().one()
            view = self._expansion_view(dict(row))
            self._remember(
                connection,
                context,
                operation="expansion_review.create",
                key=key,
                digest=digest,
                resource_id=review_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def _expansion_view(self, row: dict[str, Any]) -> ExpansionReviewView:
        decision = ExpansionDecision(row["decision"])
        return ExpansionReviewView(
            environment_id=UUID(row["environment_id"]),
            organization_id=UUID(row["organization_id"]),
            expansion_review_id=UUID(row["expansion_review_id"]),
            version=str(row["version"]),
            created_at=row["created_at"],
            created_by=UUID(row["created_by"]),
            updated_at=row["updated_at"],
            scene_id=UUID(row["scene_id"]) if row["scene_id"] else None,
            new_scope=row["new_scope"],
            differences=row["differences"],
            tests_and_receivers=row["tests_and_receivers"],
            budget=row["budget"],
            evidence_refs=row["evidence_refs"],
            reason=row["reason"],
            decision=decision,
            decision_label=EXPANSION_DECISION_LABELS[decision],
            confirmed=row["confirmed"],
        )

    def list_expansion_reviews(
        self, context: TrustedExecutionContext, *, offset: int, limit: int
    ) -> ExpansionReviewPage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            total = int(
                connection.execute(
                    select(func.count())
                    .select_from(store.expansion_review)
                    .where(
                        store.expansion_review.c.environment_id
                        == str(context.environment_id),
                        store.expansion_review.c.organization_id
                        == str(context.organization_id),
                    )
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    select(store.expansion_review)
                    .where(
                        store.expansion_review.c.environment_id
                        == str(context.environment_id),
                        store.expansion_review.c.organization_id
                        == str(context.organization_id),
                    )
                    .order_by(store.expansion_review.c.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            return ExpansionReviewPage(
                items=[self._expansion_view(dict(row)) for row in rows],
                next_cursor=str(offset + limit) if len(rows) == limit else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def get_expansion_review(
        self, context: TrustedExecutionContext, review_id: UUID
    ) -> ExpansionReviewView:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.expansion_review).where(
                        store.expansion_review.c.environment_id
                        == str(context.environment_id),
                        store.expansion_review.c.organization_id
                        == str(context.organization_id),
                        store.expansion_review.c.expansion_review_id == str(review_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise AdoptionFailure(
                    404, "EXPANSION_REVIEW_UNAVAILABLE", "当前范围没有对应扩展评审记录"
                )
            return self._expansion_view(dict(row))


def seed_reference_data(
    engine: Engine,
    environment_id: UUID,
    organization_id: UUID,
    *,
    actor_id: UUID,
) -> None:
    now = datetime.now(UTC)
    env = str(environment_id)
    org = str(organization_id)
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id', :env, true), "
                "set_config('senly.organization_id', :org, true)"
            ),
            {"env": env, "org": org},
        )
        existing = connection.execute(
            select(func.count())
            .select_from(store.adoption_cohort)
            .where(
                store.adoption_cohort.c.environment_id == env,
                store.adoption_cohort.c.organization_id == org,
            )
        ).scalar_one()
        if int(existing) > 0:
            return

        cohort_id = uuid5(organization_id, "SIMULATED:adoption:cohort:SCENE-REPORT")
        use_case_id = uuid5(organization_id, "SIMULATED:readiness:use_case:SCENE-REPORT")
        baseline_ref = uuid5(organization_id, "SIMULATED:baseline:SCENE-REPORT")
        policy_ref = uuid5(organization_id, "SIMULATED:measurement_policy:SCENE-REPORT")
        start_at = now - timedelta(days=14)
        end_at = now + timedelta(days=14)

        connection.execute(
            store.adoption_cohort.insert().values(
                environment_id=env,
                organization_id=org,
                cohort_id=str(cohort_id),
                version=1,
                created_at=now,
                created_by=str(actor_id),
                updated_at=now,
                name="门店经营日报 广东 128 店采用队列（SIMULATED）",
                scope_ref=org,
                use_case_id=str(use_case_id),
                start_at=start_at,
                end_at=end_at,
                task_set_snapshot_ref=str(
                    uuid5(organization_id, "SIMULATED:task_set:SCENE-REPORT")
                ),
                eligibility_rule_version=str(
                    uuid5(organization_id, "SIMULATED:eligibility:SCENE-REPORT")
                ),
                baseline_ref=str(baseline_ref),
                comparison_ref=None,
                measurement_policy_ref=str(policy_ref),
                verification_ref=None,
                business_confirmation_ref=None,
            )
        )
        connection.execute(
            store.adoption_task.insert().values(
                environment_id=env,
                organization_id=org,
                record_id=str(uuid5(organization_id, "SIMULATED:adoption:task:1")),
                task_cohort_id=str(cohort_id),
                recorded_by=str(actor_id),
                recorded_at=now,
                business_key="SCENE-REPORT-STORE-A-20261107",
                source_task_ref="ERP-DAILY-REPORT-20261107",
                run_id=None,
                eligible=True,
                entered_ai=True,
                adoption=Adoption.ORIGINAL.value,
                business_complete=True,
                quality_accepted=True,
                reason="门店主管在 SIMULATED 环境直接采纳日报异常跟进建议并完成核对",
                evidence_refs=["EVI-ADOPT-REPORT-01"],
                occurred_at=now,
                supersedes_record_id=None,
            )
        )
        connection.execute(
            store.value_record.insert().values(
                environment_id=env,
                organization_id=org,
                value_record_id=str(
                    uuid5(organization_id, "SIMULATED:adoption:value:SCENE-REPORT")
                ),
                version=1,
                created_at=now,
                created_by=str(actor_id),
                updated_at=now,
                task_cohort_id=str(cohort_id),
                scope_ref=org,
                start_at=start_at,
                end_at=end_at,
                measurement_policy_ref=str(policy_ref),
                baseline_ref=str(baseline_ref),
                comparison_ref=None,
                full_time_ref=None,
                cost_ref=None,
                cash_benefit_ref=None,
                released_hours_ref=None,
                working_capital_ref=None,
                incremental_revenue_ref=None,
                profit_contribution_ref=None,
                allocation_policy_ref=str(
                    uuid5(organization_id, "SIMULATED:allocation_policy:SCENE-REPORT")
                ),
                attribution_limits="仅记录 SIMULATED 观察窗口对照结果，未发生真实财务入账核算",
                measurement_kind=MeasurementKind.ESTIMATE.value,
                assumptions_ref=None,
                calculation_state=CalculationState.INSUFFICIENT_EVIDENCE.value,
                calculation_result_ref=None,
                verification_ref=None,
                finance_decision_ref=None,
                confirmed_by=None,
                confirmed_at=None,
                evidence_refs=[],
            )
        )

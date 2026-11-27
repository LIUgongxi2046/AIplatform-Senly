from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import func, select
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.sql import text

from senly.acceptance import store
from senly.acceptance.models import (
    HANDOVER_LABELS,
    ITEM_LABELS,
    STATE_LABELS,
    AcceptanceCreateInput,
    AcceptanceFailureCode,
    AcceptancePage,
    AcceptanceReviewInput,
    AcceptanceState,
    AcceptanceView,
    HandoverCreateInput,
    HandoverState,
    HandoverView,
    Independence,
    ItemState,
    SupportTerm,
    VerificationItemPage,
    VerificationItemsInput,
    VerificationItemView,
)
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource

REVIEW_DECISIONS = {"通过复核", "补充执行证据", "暂缓确认", "有条件通过", "退回"}


class AcceptanceFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class AcceptanceService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: Any | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> dict[str, str]:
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
            raise AcceptanceFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise AcceptanceFailure(
                403, AcceptanceFailureCode.DENIED.value, "当前请求超出授权动作"
            )

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: str,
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
                resource_id=UUID(resource_id),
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
        lock_key = f"acceptance:{context.environment_id}:{context.organization_id}:{operation}:{key}"
        connection.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 0))))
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
            raise AcceptanceFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: str,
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
                resource_id=resource_id,
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    @staticmethod
    def _time(value: Any) -> datetime:
        if not isinstance(value, datetime):
            raise TypeError("时间字段类型无效")
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)

    def _name_for(self, principal_id: UUID, fallback: str | None = None) -> str:
        if self.principal_name is not None:
            name = self.principal_name(principal_id)
            if name is not None and name.strip():
                return name
        if fallback is not None and fallback.strip():
            return fallback
        return str(principal_id)

    def _acceptance_view(self, row: RowMapping) -> AcceptanceView:
        state = AcceptanceState(str(row["state"]))
        return AcceptanceView(
            acceptance_id=str(row["acceptance_id"]),
            version=str(row["version"]),
            scene_id=str(row["scene_id"]),
            scene_title=str(row["scene_title"]),
            name=str(row["name"]),
            approved_scope=str(row["approved_scope"]),
            approved_scope_ref=row["approved_scope_ref"],
            owner_id=str(row["owner_id"]),
            owner_name=str(row["owner_name"]),
            config_version=str(row["config_version"]),
            fixed_count=int(row["fixed_count"]),
            target_environment=str(row["target_environment"]),
            task_set_source=str(row["task_set_source"]),
            expected_conditions=str(row["expected_conditions"]),
            review_decision=None if row["review_decision"] is None else str(row["review_decision"]),
            result_diff=None if row["result_diff"] is None else str(row["result_diff"]),
            evidence_ref=None if row["evidence_ref"] is None else str(row["evidence_ref"]),
            handling_basis=None if row["handling_basis"] is None else str(row["handling_basis"]),
            state=state.value,
            state_label=STATE_LABELS[state],
            full_scope_received=bool(row["full_scope_received"]),
            remaining_conditions=(
                None if row["remaining_conditions"] is None else str(row["remaining_conditions"])
            ),
            created_at=self._time(row["created_at"]),
            created_by=str(row["created_by"]),
            updated_at=self._time(row["updated_at"]),
        )

    def _acceptance_row(
        self, connection: Connection, scope: dict[str, str], acceptance_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.acceptance).where(
            store.acceptance.c.environment_id == scope["environment"],
            store.acceptance.c.organization_id == scope["organization"],
            store.acceptance.c.acceptance_id == acceptance_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise AcceptanceFailure(
                404, AcceptanceFailureCode.UNAVAILABLE.value, "当前范围没有对应验收记录"
            )
        return row

    def create_acceptance(
        self, context: TrustedExecutionContext, body: AcceptanceCreateInput, key: str
    ) -> AcceptanceView:
        self._require_action(context, "acceptance.create")
        digest = parameter_digest({"actor": str(context.executor_id), **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "acceptance.create", key, digest)
            if replay is not None:
                return AcceptanceView.model_validate(replay)
            acceptance_id = str(store.new_id())
            connection.execute(
                store.acceptance.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    acceptance_id=acceptance_id,
                    version=1,
                    scene_id=body.scene_id,
                    scene_title=body.scene_title,
                    name=body.name,
                    approved_scope=body.approved_scope,
                    approved_scope_ref=(None if body.approved_scope_ref is None
                                        else str(body.approved_scope_ref)),
                    owner_id=str(context.executor_id),
                    owner_name=self._name_for(context.executor_id),
                    config_version=body.config_version,
                    fixed_count=body.fixed_count,
                    target_environment=body.target_environment,
                    task_set_source=body.task_set_source,
                    expected_conditions=body.expected_conditions,
                    state=AcceptanceState.DRAFT.value,
                    full_scope_received=False,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=acceptance_id,
                event_type="acceptance.create",
                object_ref=f"acceptance.acceptance/{acceptance_id}",
                object_version=1,
                evidence=[key],
            )
            view = self._acceptance_view(
                self._acceptance_row(connection, scope, acceptance_id, lock=True)
            )
            self._remember(
                connection, context, operation="acceptance.create", key=key, digest=digest,
                resource_id=acceptance_id, version=1, response=view.model_dump(mode="json"),
            )
            return view

    def list_acceptances(
        self,
        context: TrustedExecutionContext,
        *,
        query: str | None,
        state: AcceptanceState | None,
        cursor: str | None,
        limit: int,
    ) -> AcceptancePage:
        self._require_action(context, "acceptance.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.acceptance).where(
                store.acceptance.c.environment_id == scope["environment"],
                store.acceptance.c.organization_id == scope["organization"],
            )
            if state is not None:
                statement = statement.where(store.acceptance.c.state == state.value)
            if query:
                pattern = f"%{query}%"
                statement = statement.where(
                    store.acceptance.c.name.like(pattern)
                    | store.acceptance.c.scene_title.like(pattern)
                )
            statement = statement.order_by(store.acceptance.c.updated_at.desc()).limit(limit + 1)
            rows = connection.execute(statement).mappings().all()
            items = [self._acceptance_view(row) for row in rows[:limit]]
            next_cursor = items[-1].acceptance_id if len(rows) > limit else None
            return AcceptancePage(items=items, next_cursor=next_cursor)

    def get_acceptance(
        self, context: TrustedExecutionContext, acceptance_id: str
    ) -> AcceptanceView:
        self._require_action(context, "acceptance.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._acceptance_view(
                self._acceptance_row(connection, scope, acceptance_id, lock=False)
            )

    def review_acceptance(
        self,
        context: TrustedExecutionContext,
        acceptance_id: str,
        body: AcceptanceReviewInput,
        key: str,
    ) -> AcceptanceView:
        self._require_action(context, "acceptance.review")
        digest = parameter_digest(
            {"acceptance_id": acceptance_id, "actor": str(context.executor_id),
             **body.model_dump(mode="json")}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replayed = self._replay(connection, context, "acceptance.review", key, digest)
            if replayed is not None:
                return AcceptanceView.model_validate(replayed)
            row = self._acceptance_row(connection, scope, acceptance_id, lock=True)
            if self._received_handover_id(connection, scope, acceptance_id) is not None:
                raise AcceptanceFailure(409, AcceptanceFailureCode.DEPENDENCY.value, "已移交范围需要登记新一轮验收")
            if body.review_decision not in REVIEW_DECISIONS:
                raise AcceptanceFailure(
                    422, AcceptanceFailureCode.INVALID.value, "复核结论取值无效"
                )
            items = connection.execute(
                select(store.verification_item).where(
                    store.verification_item.c.environment_id == scope["environment"],
                    store.verification_item.c.organization_id == scope["organization"],
                    store.verification_item.c.acceptance_id == acceptance_id,
                )
            ).mappings().all()
            state = AcceptanceState.REVIEW_PENDING.value
            full_scope_received = False
            if body.review_decision == "通过复核":
                required = [
                    item
                    for item in items
                    if item["requested_result"] != ItemState.NOT_APPLICABLE.value
                ]
                if (
                    required and len(items) == int(row["fixed_count"])
                    and str(context.executor_id) != str(row["created_by"])
                    and all(
                        item["requested_result"] == ItemState.PASSED.value
                        and item["independence"] == Independence.INDEPENDENT.value
                        and item["recorded_by"] != row["created_by"]
                        and item["actual_result_ref"] and item["evidence_refs"]
                        for item in required
                    )
                ):
                    state = AcceptanceState.PASSED.value
                    full_scope_received = True
            elif body.review_decision == "补充执行证据":
                state = AcceptanceState.REVIEW_PENDING.value
            elif body.review_decision == "暂缓确认":
                state = AcceptanceState.BLOCKED.value
            elif body.review_decision == "有条件通过":
                state = AcceptanceState.CONDITIONAL.value
            elif body.review_decision == "退回":
                state = AcceptanceState.REJECTED.value
            version = int(row["version"]) + 1
            connection.execute(
                store.acceptance.update()
                .where(
                    store.acceptance.c.environment_id == scope["environment"],
                    store.acceptance.c.organization_id == scope["organization"],
                    store.acceptance.c.acceptance_id == acceptance_id,
                )
                .values(
                    review_decision=body.review_decision,
                    result_diff=body.result_diff,
                    evidence_ref=body.evidence_ref,
                    handling_basis=body.handling_basis,
                    remaining_conditions=body.remaining_conditions,
                    state=state,
                    full_scope_received=full_scope_received,
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=acceptance_id,
                event_type="acceptance.review",
                object_ref=f"acceptance.acceptance/{acceptance_id}",
                object_version=version,
                evidence=[key, body.evidence_ref],
            )
            view = self._acceptance_view(
                self._acceptance_row(connection, scope, acceptance_id, lock=True)
            )
            self._remember(
                connection,
                context,
                operation="acceptance.review",
                key=key,
                digest=digest,
                resource_id=acceptance_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def _item_view(self, row: RowMapping) -> VerificationItemView:
        state = ItemState(str(row["requested_result"]))
        return VerificationItemView(
            item_id=str(row["item_id"]),
            acceptance_id=str(row["acceptance_id"]),
            version=str(row["version"]),
            assertion=str(row["assertion"]),
            requested_result=state.value,
            requested_result_label=ITEM_LABELS[state],
            actual_result_ref=(
                None if row["actual_result_ref"] is None else str(row["actual_result_ref"])
            ),
            evidence_refs=list(row["evidence_refs"]),
            notes=None if row["notes"] is None else str(row["notes"]),
            independence=str(row["independence"]),
            recorded_by=str(row["recorded_by"]),
            recorded_at=self._time(row["recorded_at"]),
        )

    def _items_page(
        self, connection: Connection, scope: dict[str, str], acceptance_id: str, fixed_count: int
    ) -> VerificationItemPage:
        rows = (
            connection.execute(
                select(store.verification_item)
                .where(
                    store.verification_item.c.environment_id == scope["environment"],
                    store.verification_item.c.organization_id == scope["organization"],
                    store.verification_item.c.acceptance_id == acceptance_id,
                )
                .order_by(store.verification_item.c.recorded_at)
            )
            .mappings()
            .all()
        )
        items = [self._item_view(row) for row in rows]
        return VerificationItemPage(
            items=items,
            next_cursor=None,
            original_denominator=fixed_count,
        )

    def list_items(
        self, context: TrustedExecutionContext, acceptance_id: str
    ) -> VerificationItemPage:
        self._require_action(context, "acceptance.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = self._acceptance_row(connection, scope, acceptance_id, lock=False)
            return self._items_page(connection, scope, acceptance_id, int(row["fixed_count"]))

    def record_items(
        self,
        context: TrustedExecutionContext,
        acceptance_id: str,
        body: VerificationItemsInput,
        key: str,
    ) -> VerificationItemPage:
        self._require_action(context, "acceptance.record")
        digest = parameter_digest(
            {"acceptance_id": acceptance_id, "actor": str(context.executor_id),
             **body.model_dump(mode="json")}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replayed = self._replay(connection, context, "acceptance.record_items", key, digest)
            if replayed is not None:
                return VerificationItemPage.model_validate(replayed)
            row = self._acceptance_row(connection, scope, acceptance_id, lock=True)
            if self._received_handover_id(connection, scope, acceptance_id) is not None:
                raise AcceptanceFailure(409, AcceptanceFailureCode.DEPENDENCY.value, "已移交范围需要登记新一轮验收")
            table = store.verification_item
            same_acceptance = (
                table.c.environment_id == scope["environment"],
                table.c.organization_id == scope["organization"],
                table.c.acceptance_id == acceptance_id,
            )
            existing = {
                item["item_id"]: item for item in
                connection.execute(select(table).where(*same_acceptance)).mappings()
            }
            fixed_count = int(row["fixed_count"])
            if len(existing) + sum(item.item_id is None for item in body.items) > fixed_count:
                raise AcceptanceFailure(409, AcceptanceFailureCode.DEPENDENCY.value, "核查项超出批准分母")
            supplied_ids = [item.item_id for item in body.items if item.item_id is not None]
            if len(supplied_ids) != len(set(supplied_ids)):
                raise AcceptanceFailure(422, AcceptanceFailureCode.INVALID.value, "同一核查项不能重复登记")
            for item in body.items:
                if item.requested_result in {ItemState.PASSED, ItemState.FAILED} and (
                    not item.actual_result_ref or not item.evidence_refs
                ):
                    raise AcceptanceFailure(422, AcceptanceFailureCode.INVALID.value, "结果和来源证据必须齐备")
                if item.requested_result is ItemState.PASSED and (
                    item.independence is not Independence.INDEPENDENT
                    or str(context.executor_id) == str(row["created_by"])
                ):
                    raise AcceptanceFailure(409, AcceptanceFailureCode.DEPENDENCY.value, "通过结果需要独立核验人")
                if item.requested_result is ItemState.NOT_APPLICABLE and (
                    not item.notes or not item.evidence_refs
                    or str(context.executor_id) == str(row["created_by"])
                ):
                    raise AcceptanceFailure(409, AcceptanceFailureCode.DEPENDENCY.value, "不适用结论需要独立核验及依据")
                values = item.model_dump(mode="json", exclude={"item_id", "assertion"})
                values.update(recorded_by=str(context.executor_id), recorded_at=now)
                if item.item_id is None:
                    connection.execute(table.insert().values(
                        environment_id=scope["environment"], organization_id=scope["organization"],
                        acceptance_id=acceptance_id, item_id=str(store.new_id()),
                        version=1, assertion=item.assertion, **values,
                    ))
                    continue
                original = existing.get(item.item_id)
                if original is None:
                    raise AcceptanceFailure(404, AcceptanceFailureCode.UNAVAILABLE.value, "该核查项不属于当前验收范围")
                applicability_changed = (
                    (original["requested_result"] == ItemState.NOT_APPLICABLE.value)
                    != (item.requested_result is ItemState.NOT_APPLICABLE)
                )
                if original["assertion"] != item.assertion or applicability_changed:
                    raise AcceptanceFailure(409, AcceptanceFailureCode.DEPENDENCY.value, "原核查断言及适用条件已经固定")
                connection.execute(table.update().where(
                    *same_acceptance, table.c.item_id == item.item_id
                ).values(version=int(original["version"]) + 1, **values))
            version = int(row["version"]) + 1
            connection.execute(store.acceptance.update().where(
                store.acceptance.c.environment_id == scope["environment"],
                store.acceptance.c.organization_id == scope["organization"],
                store.acceptance.c.acceptance_id == acceptance_id,
            ).values(version=version, state=AcceptanceState.REVIEW_PENDING.value,
                     full_scope_received=False, updated_at=now))
            self._audit(
                connection,
                context,
                resource_id=acceptance_id,
                event_type="acceptance.record_items",
                object_ref=f"acceptance.acceptance/{acceptance_id}",
                object_version=version,
                evidence=[key],
            )
            view = self._items_page(connection, scope, acceptance_id, fixed_count)
            self._remember(
                connection,
                context,
                operation="acceptance.record_items",
                key=key,
                digest=digest,
                resource_id=acceptance_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def _handover_view(self, row: RowMapping) -> HandoverView:
        state = HandoverState(str(row["state"]))
        return HandoverView(
            handover_id=str(row["handover_id"]),
            acceptance_id=str(row["acceptance_id"]),
            version=str(row["version"]),
            receiver_team=str(row["receiver_team"]),
            asset_package=str(row["asset_package"]),
            independent_operations=str(row["independent_operations"]),
            support_term=str(row["support_term"]),
            support_ends_at=(
                None if row["support_ends_at"] is None else self._time(row["support_ends_at"])
            ),
            evidence_ref=str(row["evidence_ref"]),
            handling_basis=str(row["handling_basis"]),
            state=state.value,
            state_label=HANDOVER_LABELS[state],
            created_at=self._time(row["created_at"]),
            created_by=str(row["created_by"]),
            updated_at=self._time(row["updated_at"]),
        )

    def get_handover(
        self, context: TrustedExecutionContext, acceptance_id: str
    ) -> HandoverView | None:
        self._require_action(context, "acceptance.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.handover)
                    .where(
                        store.handover.c.environment_id == scope["environment"],
                        store.handover.c.organization_id == scope["organization"],
                        store.handover.c.acceptance_id == acceptance_id,
                    )
                    .order_by(store.handover.c.created_at.desc())
                )
                .mappings()
                .first()
            )
            return None if row is None else self._handover_view(row)

    def _received_handover_id(
        self, connection: Connection, scope: dict[str, str], acceptance_id: str
    ) -> str | None:
        return connection.scalar(select(store.handover.c.handover_id).where(
            store.handover.c.environment_id == scope["environment"],
            store.handover.c.organization_id == scope["organization"],
            store.handover.c.acceptance_id == acceptance_id,
            store.handover.c.state == HandoverState.RECEIVED.value,
        ).order_by(store.handover.c.created_at.desc()).limit(1))

    def read_current_handover_for_scene(
        self, context: TrustedExecutionContext, scene_id: UUID, scope_ref: UUID
    ) -> str | None:
        self._require_action(context, "acceptance.read")
        acceptance = store.acceptance
        handover = store.handover
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return connection.scalar(select(handover.c.handover_id).join(
                acceptance,
                (acceptance.c.environment_id == handover.c.environment_id)
                & (acceptance.c.organization_id == handover.c.organization_id)
                & (acceptance.c.acceptance_id == handover.c.acceptance_id),
            ).where(
                acceptance.c.environment_id == scope["environment"],
                acceptance.c.organization_id == scope["organization"],
                acceptance.c.scene_id == str(scene_id),
                acceptance.c.approved_scope_ref == str(scope_ref),
                acceptance.c.state == AcceptanceState.PASSED.value,
                acceptance.c.full_scope_received.is_(True),
                handover.c.state == HandoverState.RECEIVED.value,
                handover.c.created_by != acceptance.c.created_by,
            ).order_by(handover.c.created_at.desc()).limit(1))

    def create_handover(
        self,
        context: TrustedExecutionContext,
        acceptance_id: str,
        body: HandoverCreateInput,
        key: str,
    ) -> HandoverView:
        self._require_action(context, "acceptance.handover")
        digest = parameter_digest(
            {"acceptance_id": acceptance_id, "actor": str(context.executor_id),
             **body.model_dump(mode="json")}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replayed = self._replay(connection, context, "acceptance.handover", key, digest)
            if replayed is not None:
                return HandoverView.model_validate(replayed)
            row = self._acceptance_row(connection, scope, acceptance_id, lock=True)
            if (
                not row["full_scope_received"] or row["state"] != AcceptanceState.PASSED.value
                or str(context.executor_id) == str(row["created_by"])
            ):
                raise AcceptanceFailure(409, AcceptanceFailureCode.DEPENDENCY.value, "移交需要完整验收和独立运营接收人")
            if self._received_handover_id(connection, scope, acceptance_id) is not None:
                raise AcceptanceFailure(409, AcceptanceFailureCode.DEPENDENCY.value, "当前范围已有运营接收回执")
            if body.support_term == SupportTerm.FIXED_TERM and (
                body.support_ends_at is None or body.support_ends_at <= now
            ):
                raise AcceptanceFailure(
                    422, AcceptanceFailureCode.INVALID.value, "固定支持期限需要有效的未来截止时间"
                )
            handover_id = str(store.new_id())
            connection.execute(
                store.handover.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    handover_id=handover_id,
                    acceptance_id=acceptance_id,
                    version=1,
                    receiver_team=body.receiver_team,
                    asset_package=body.asset_package,
                    independent_operations=body.independent_operations,
                    support_term=body.support_term.value,
                    support_ends_at=body.support_ends_at,
                    evidence_ref=body.evidence_ref,
                    handling_basis=body.handling_basis,
                    state=HandoverState.RECEIVED.value,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=acceptance_id,
                event_type="acceptance.handover",
                object_ref=f"acceptance.handover/{handover_id}",
                object_version=1,
                evidence=[key, body.evidence_ref],
            )
            view = self._handover_view(
                connection.execute(
                    select(store.handover)
                    .where(
                        store.handover.c.environment_id == scope["environment"],
                        store.handover.c.organization_id == scope["organization"],
                        store.handover.c.handover_id == handover_id,
                    )
                )
                .mappings()
                .one()
            )
            self._remember(
                connection,
                context,
                operation="acceptance.handover",
                key=key,
                digest=digest,
                resource_id=acceptance_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view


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
            .select_from(store.acceptance)
            .where(
                store.acceptance.c.environment_id == env,
                store.acceptance.c.organization_id == org,
            )
        ).scalar_one()
        if int(existing) > 0:
            return

        acc_id = str(uuid5(organization_id, "SIMULATED:acceptance:SCENE-REPORT"))
        connection.execute(
            store.acceptance.insert().values(
                environment_id=env,
                organization_id=org,
                acceptance_id=acc_id,
                version=1,
                scene_id="SCENE-REPORT",
                scene_title="门店经营日报",
                name="门店经营日报 v2.4.1 独立业务验收（SIMULATED）",
                approved_scope="广东 128 家门店经营指标分析与异常交接",
                owner_id=str(actor_id),
                owner_name="SIMULATED管理",
                config_version="v2.4.1",
                fixed_count=12,
                target_environment="SIMULATED",
                task_set_source="SIMULATED 固定业务任务样本集（12项）",
                expected_conditions="指标口径与 ERP 日结一致，数据过期或部分缺失阻断结论生成",
                review_decision="通过复核",
                result_diff=(
                    "全部 12 项固定业务任务在 SIMULATED 环境核验一致，"
                    "生产 ENV02 接入待企业条件"
                ),
                evidence_ref="EVI-ACC-REPORT-v2.4.1",
                handling_basis="核对指标版本 v1.6 与 FR30 异常交接单据回执后确认",
                state=AcceptanceState.PASSED.value,
                full_scope_received=True,
                remaining_conditions=None,
                created_at=now,
                created_by=str(actor_id),
                updated_at=now,
            )
        )
        items = [
            (
                "item-1",
                "已核查指标查询与口径版本 v1.6 一致，数值不经过模型改写",
                ItemState.PASSED.value,
                "SIMULATED-RUN-REPORT-01",
                ["EVI-ACC-REPORT-01"],
                "在 SIMULATED 环境复核通过",
                "Independent",
            ),
            (
                "item-2",
                "数据水位过期或门店无权限时阻断生成经营异常与分析结论",
                ItemState.PASSED.value,
                "SIMULATED-RUN-REPORT-02",
                ["EVI-ACC-REPORT-02"],
                "已验证 403/409 拦截保持有效",
                "Independent",
            ),
        ]
        for suffix, assertion, req_result, actual_ref, evi_refs, notes, indep in items:
            connection.execute(
                store.verification_item.insert().values(
                    environment_id=env,
                    organization_id=org,
                    item_id=str(uuid5(organization_id, f"SIMULATED:acceptance:item:{suffix}")),
                    acceptance_id=acc_id,
                    version=1,
                    assertion=assertion,
                    requested_result=req_result,
                    actual_result_ref=actual_ref,
                    evidence_refs=evi_refs,
                    notes=notes,
                    independence=indep,
                    recorded_by=str(actor_id),
                    recorded_at=now,
                )
            )

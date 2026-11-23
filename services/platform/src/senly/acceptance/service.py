from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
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
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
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
            return self._acceptance_view(
                self._acceptance_row(connection, scope, acceptance_id, lock=True)
            )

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
            {
                "acceptance_id": acceptance_id,
                "review_decision": body.review_decision,
                "result_diff": body.result_diff,
                "key": key,
            }
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replayed = self._replay(connection, context, "acceptance.review", key, digest)
            if replayed is not None:
                return AcceptanceView.model_validate(replayed)
            row = self._acceptance_row(connection, scope, acceptance_id, lock=True)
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
                if required and all(
                    item["requested_result"] == ItemState.PASSED.value for item in required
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
                    updated_at=now,
                )
            )
            version = int(row["version"])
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
        self, connection: Connection, scope: dict[str, str], acceptance_id: str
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
            original_denominator=len(items),
        )

    def list_items(
        self, context: TrustedExecutionContext, acceptance_id: str
    ) -> VerificationItemPage:
        self._require_action(context, "acceptance.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            self._acceptance_row(connection, scope, acceptance_id, lock=False)
            return self._items_page(connection, scope, acceptance_id)

    def record_items(
        self,
        context: TrustedExecutionContext,
        acceptance_id: str,
        body: VerificationItemsInput,
        key: str,
    ) -> VerificationItemPage:
        self._require_action(context, "acceptance.record")
        digest = parameter_digest(
            {
                "acceptance_id": acceptance_id,
                "items": [item.model_dump(mode="json") for item in body.items],
                "key": key,
            }
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replayed = self._replay(connection, context, "acceptance.record_items", key, digest)
            if replayed is not None:
                return VerificationItemPage.model_validate(replayed)
            row = self._acceptance_row(connection, scope, acceptance_id, lock=True)
            version = int(row["version"])
            for item in body.items:
                item_id = item.item_id if item.item_id is not None else str(store.new_id())
                statement = pg_insert(store.verification_item).values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    item_id=item_id,
                    acceptance_id=acceptance_id,
                    version=1,
                    assertion=item.assertion,
                    requested_result=item.requested_result.value,
                    actual_result_ref=item.actual_result_ref,
                    evidence_refs=item.evidence_refs,
                    notes=item.notes,
                    independence=item.independence.value,
                    recorded_by=str(context.executor_id),
                    recorded_at=now,
                )
                statement = statement.on_conflict_do_update(
                    index_elements=[
                        "environment_id",
                        "organization_id",
                        "item_id",
                    ],
                    set_={
                        "assertion": item.assertion,
                        "requested_result": item.requested_result.value,
                        "actual_result_ref": item.actual_result_ref,
                        "evidence_refs": item.evidence_refs,
                        "notes": item.notes,
                        "independence": item.independence.value,
                        "recorded_by": str(context.executor_id),
                        "recorded_at": now,
                    },
                )
                connection.execute(statement)
            self._audit(
                connection,
                context,
                resource_id=acceptance_id,
                event_type="acceptance.record_items",
                object_ref=f"acceptance.acceptance/{acceptance_id}",
                object_version=version,
                evidence=[key],
            )
            view = self._items_page(connection, scope, acceptance_id)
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

    def create_handover(
        self,
        context: TrustedExecutionContext,
        acceptance_id: str,
        body: HandoverCreateInput,
        key: str,
    ) -> HandoverView:
        self._require_action(context, "acceptance.handover")
        digest = parameter_digest(
            {"acceptance_id": acceptance_id, "receiver_team": body.receiver_team, "key": key}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replayed = self._replay(connection, context, "acceptance.handover", key, digest)
            if replayed is not None:
                return HandoverView.model_validate(replayed)
            self._acceptance_row(connection, scope, acceptance_id, lock=True)
            if body.support_term == SupportTerm.FIXED_TERM and body.support_ends_at is None:
                raise AcceptanceFailure(
                    422, AcceptanceFailureCode.INVALID.value, "固定支持期限需要填写截止时间"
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

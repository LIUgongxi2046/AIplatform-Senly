from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.recall import store
from senly.recall.models import (
    NOTICE_STATUS_LABELS,
    DisposalRecordInput,
    NoticeCreateInput,
    NoticePage,
    NoticeStatus,
    NoticeView,
    RecallAnalyzeView,
    RecallFailureCode,
    ResolveGapInput,
    ScopeConfirmInput,
    StoreTaskView,
    TaskAssignInput,
)

ScopeAnalyzer = Callable[[TrustedExecutionContext, NoticeView], dict[str, Any]]
OnTasksAssigned = Callable[
    [TrustedExecutionContext, NoticeView, list[StoreTaskView]], dict[str, str]
]


class RecallFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class RecallService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: Callable[[UUID], str | None] | None = None,
        scope_analyzer: ScopeAnalyzer | None = None,
        on_tasks_assigned: OnTasksAssigned | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name
        self.scope_analyzer = scope_analyzer
        self.on_tasks_assigned = on_tasks_assigned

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
            raise RecallFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise RecallFailure(403, RecallFailureCode.DENIED.value, "当前请求超出授权动作")

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: UUID,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: list[str],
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
            raise RecallFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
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

    def _name(self, context: TrustedExecutionContext) -> str:
        if self.principal_name is not None:
            name = self.principal_name(context.executor_id)
            if name is not None and name.strip():
                return name
        return str(context.executor_id)

    def _notice_row(
        self, connection: Connection, scope: dict[str, str], recall_id: str, *, lock: bool
    ) -> RowMapping:
        stmt = select(store.notice).where(
            store.notice.c.environment_id == scope["environment"],
            store.notice.c.organization_id == scope["organization"],
            store.notice.c.recall_id == recall_id,
        )
        if lock:
            stmt = stmt.with_for_update()
        row = connection.execute(stmt).mappings().one_or_none()
        if row is None:
            raise RecallFailure(
                404, RecallFailureCode.UNAVAILABLE.value, "当前范围没有对应召回通知"
            )
        return row

    def _task_view(self, row: RowMapping) -> StoreTaskView:
        return StoreTaskView(
            task_id=str(row["task_id"]),
            recall_id=str(row["recall_id"]),
            store_id=str(row["store_id"]),
            store_name=str(row["store_name"]),
            assignee_id=str(row["assignee_id"]),
            assignee_name=str(row["assignee_name"]),
            target_qty=int(row["target_qty"]),
            disposed_qty=int(row["disposed_qty"]),
            quarantined_qty=int(row["quarantined_qty"]),
            acceptance_status=str(row["acceptance_status"]),
            disposal_status=str(row["disposal_status"]),
            source_disposal_ref=row["source_disposal_ref"],
            evidence_note=row["evidence_note"],
            deadline_at=str(row["deadline_at"]),
            requirement=str(row["requirement"]),
            case_id=row["case_id"],
            updated_at=store.utc(row["updated_at"]),
        )

    def _notice_view(
        self, connection: Connection, scope: dict[str, str], row: RowMapping
    ) -> NoticeView:
        task_rows = (
            connection.execute(
                select(store.store_task)
                .where(
                    store.store_task.c.environment_id == scope["environment"],
                    store.store_task.c.organization_id == scope["organization"],
                    store.store_task.c.recall_id == row["recall_id"],
                )
                .order_by(store.store_task.c.store_id)
            )
            .mappings()
            .all()
        )
        tasks = [self._task_view(item) for item in task_rows]
        completed = sum(1 for t in tasks if t.disposal_status == "Disposed")
        pending = len(tasks) - completed
        status = NoticeStatus(str(row["status"]))
        return NoticeView(
            recall_id=str(row["recall_id"]),
            recall_number=str(row["recall_number"]),
            notice_version=str(row["notice_version"]),
            product_name=str(row["product_name"]),
            sku=str(row["sku"]),
            batch_number=str(row["batch_number"]),
            affected_store_count=int(row["affected_store_count"]),
            pending_task_count=pending,
            completed_task_count=completed,
            has_trace_gap=bool(row["has_trace_gap"]),
            trace_gap_detail=str(row["trace_gap_detail"]),
            scope_confirmed=bool(row["scope_confirmed"]),
            scope_confirmed_by=row["scope_confirmed_by"],
            scope_confirmed_at=(
                store.utc(row["scope_confirmed_at"])
                if row["scope_confirmed_at"] is not None
                else None
            ),
            scope_confirm_basis=row["scope_confirm_basis"],
            status=status.value,
            status_label=NOTICE_STATUS_LABELS[status],
            tasks=tasks,
            version=int(row["version"]),
            created_at=store.utc(row["created_at"]),
            updated_at=store.utc(row["updated_at"]),
        )

    def list_notices(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> NoticePage:
        self._require_action(context, "recall.notice.read")
        offset = int(cursor) if cursor is not None else 0
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            stmt = select(store.notice).where(
                store.notice.c.environment_id == scope["environment"],
                store.notice.c.organization_id == scope["organization"],
            )
            if status:
                stmt = stmt.where(store.notice.c.status == status)
            if query:
                pattern = f"%{query}%"
                stmt = stmt.where(
                    store.notice.c.recall_number.ilike(pattern)
                    | store.notice.c.product_name.ilike(pattern)
                    | store.notice.c.batch_number.ilike(pattern)
                )
            total = len(connection.execute(stmt).mappings().all())
            rows = (
                connection.execute(
                    stmt.order_by(store.notice.c.recall_number).offset(offset).limit(limit)
                )
                .mappings()
                .all()
            )
            items = [self._notice_view(connection, scope, row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return NoticePage(items=items, next_cursor=next_cursor, total=total)

    def get_notice(self, context: TrustedExecutionContext, recall_id: str) -> NoticeView:
        self._require_action(context, "recall.notice.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._notice_row(connection, scope, recall_id, lock=False)
            return self._notice_view(connection, scope, row)

    def create_notice(
        self, context: TrustedExecutionContext, body: NoticeCreateInput, key: str
    ) -> NoticeView:
        self._require_action(context, "recall.notice.write")
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_notice", key, digest)
            if replay is not None:
                return NoticeView.model_validate(replay)
            recall_id = str(store.new_id())
            connection.execute(
                store.notice.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    recall_id=recall_id,
                    recall_number=body.recall_number,
                    notice_version=body.notice_version,
                    product_name=body.product_name,
                    sku=body.sku,
                    batch_number=body.batch_number,
                    affected_store_count=len(body.stores),
                    has_trace_gap=body.has_trace_gap,
                    trace_gap_detail=body.trace_gap_detail,
                    scope_confirmed=False,
                    status=NoticeStatus.PENDING_SCOPE.value,
                    version=1,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            for item in body.stores:
                connection.execute(
                    store.store_task.insert().values(
                        environment_id=scope["environment"],
                        organization_id=scope["organization"],
                        task_id=str(store.new_id()),
                        recall_id=recall_id,
                        store_id=item.store_id,
                        store_name=item.store_name,
                        assignee_id=str(context.executor_id),
                        assignee_name=item.assignee_name,
                        target_qty=item.target_qty,
                        disposed_qty=0,
                        quarantined_qty=0,
                        acceptance_status="Pending",
                        disposal_status="Pending",
                        deadline_at="2026-11-30 18:00",
                        requirement=(
                            f"仅处理 {body.batch_number}，按实盘数量、隔离数量和处置证据回传。"
                        ),
                        updated_at=now,
                    )
                )
            self._audit(
                connection,
                context,
                resource_id=UUID(recall_id),
                event_type="recall.notice.created",
                object_ref=f"recall.notice:{recall_id}",
                object_version=1,
                evidence=[body.recall_number, body.batch_number],
            )
            view = self._notice_view(
                connection, scope, self._notice_row(connection, scope, recall_id, lock=True)
            )
            self._remember(
                connection,
                context,
                operation="create_notice",
                key=key,
                digest=digest,
                resource_id=recall_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def resolve_gap(
        self,
        context: TrustedExecutionContext,
        recall_id: str,
        body: ResolveGapInput,
        key: str,
    ) -> NoticeView:
        self._require_action(context, "recall.scope.confirm")
        digest = parameter_digest({"recall_id": recall_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "resolve_gap", key, digest)
            if replay is not None:
                return NoticeView.model_validate(replay)
            row = self._notice_row(connection, scope, recall_id, lock=True)
            version = int(row["version"]) + 1
            connection.execute(
                store.notice.update()
                .where(
                    store.notice.c.environment_id == scope["environment"],
                    store.notice.c.organization_id == scope["organization"],
                    store.notice.c.recall_id == recall_id,
                )
                .values(
                    has_trace_gap=False,
                    trace_gap_detail=f"流向缺口已核查关闭：{body.verification_basis}",
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(recall_id),
                event_type="recall.gap.resolved",
                object_ref=f"recall.notice:{recall_id}",
                object_version=version,
                evidence=[body.verification_basis],
            )
            view = self._notice_view(
                connection, scope, self._notice_row(connection, scope, recall_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="resolve_gap",
                key=key,
                digest=digest,
                resource_id=recall_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def confirm_scope(
        self,
        context: TrustedExecutionContext,
        recall_id: str,
        body: ScopeConfirmInput,
        key: str,
    ) -> NoticeView:
        self._require_action(context, "recall.scope.confirm")
        digest = parameter_digest({"recall_id": recall_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "confirm_scope", key, digest)
            if replay is not None:
                return NoticeView.model_validate(replay)
            row = self._notice_row(connection, scope, recall_id, lock=True)
            if bool(row["has_trace_gap"]):
                raise RecallFailure(
                    409,
                    RecallFailureCode.TRACE_GAP.value,
                    "存在未核查批次流向缺口，不得确认完整召回范围",
                )
            version = int(row["version"]) + 1
            connection.execute(
                store.notice.update()
                .where(
                    store.notice.c.environment_id == scope["environment"],
                    store.notice.c.organization_id == scope["organization"],
                    store.notice.c.recall_id == recall_id,
                )
                .values(
                    scope_confirmed=True,
                    scope_confirmed_by=self._name(context),
                    scope_confirmed_at=now,
                    scope_confirm_basis=body.basis,
                    status=NoticeStatus.SCOPE_CONFIRMED.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(recall_id),
                event_type="recall.scope.confirmed",
                object_ref=f"recall.notice:{recall_id}",
                object_version=version,
                evidence=[body.basis],
            )
            view = self._notice_view(
                connection, scope, self._notice_row(connection, scope, recall_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="confirm_scope",
                key=key,
                digest=digest,
                resource_id=recall_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def assign_tasks(
        self,
        context: TrustedExecutionContext,
        recall_id: str,
        body: TaskAssignInput,
        key: str,
    ) -> NoticeView:
        self._require_action(context, "recall.task.assign")
        digest = parameter_digest({"recall_id": recall_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        assigned_tasks: list[StoreTaskView] = []
        notice_view: NoticeView | None = None
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "assign_tasks", key, digest)
            if replay is not None:
                return NoticeView.model_validate(replay)
            row = self._notice_row(connection, scope, recall_id, lock=True)
            if not bool(row["scope_confirmed"]):
                raise RecallFailure(
                    409,
                    RecallFailureCode.SCOPE_NOT_CONFIRMED.value,
                    "请先完成质量范围确认后再分配处置任务",
                )
            task_stmt = select(store.store_task).where(
                store.store_task.c.environment_id == scope["environment"],
                store.store_task.c.organization_id == scope["organization"],
                store.store_task.c.recall_id == recall_id,
            )
            if body.task_ids:
                task_stmt = task_stmt.where(store.store_task.c.task_id.in_(body.task_ids))
            task_rows = connection.execute(task_stmt.with_for_update()).mappings().all()
            if not task_rows:
                raise RecallFailure(
                    404, RecallFailureCode.UNAVAILABLE.value, "当前召回通知没有可分配的门店任务"
                )
            for item in task_rows:
                connection.execute(
                    store.store_task.update()
                    .where(
                        store.store_task.c.environment_id == scope["environment"],
                        store.store_task.c.organization_id == scope["organization"],
                        store.store_task.c.task_id == item["task_id"],
                    )
                    .values(
                        assignee_name=body.assignee_name,
                        deadline_at=body.deadline_at,
                        requirement=body.requirement,
                        acceptance_status="Accepted",
                        updated_at=now,
                    )
                )
            version = int(row["version"]) + 1
            connection.execute(
                store.notice.update()
                .where(
                    store.notice.c.environment_id == scope["environment"],
                    store.notice.c.organization_id == scope["organization"],
                    store.notice.c.recall_id == recall_id,
                )
                .values(
                    status=NoticeStatus.ASSIGNED.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(recall_id),
                event_type="recall.tasks.assigned",
                object_ref=f"recall.notice:{recall_id}",
                object_version=version,
                evidence=[body.assignee_name, body.deadline_at],
            )
            notice_view = self._notice_view(
                connection, scope, self._notice_row(connection, scope, recall_id, lock=False)
            )
            assigned_tasks = [
                t
                for t in notice_view.tasks
                if not body.task_ids or t.task_id in body.task_ids
            ]
        if self.on_tasks_assigned is not None and notice_view is not None and assigned_tasks:
            case_map = self.on_tasks_assigned(context, notice_view, assigned_tasks)
            if case_map:
                with self.engine.begin() as connection:
                    scope = self._scope(connection, context)
                    for task_id, case_id in case_map.items():
                        connection.execute(
                            store.store_task.update()
                            .where(
                                store.store_task.c.environment_id == scope["environment"],
                                store.store_task.c.organization_id == scope["organization"],
                                store.store_task.c.task_id == task_id,
                            )
                            .values(case_id=case_id, updated_at=datetime.now(UTC))
                        )
                    notice_view = self._notice_view(
                        connection,
                        scope,
                        self._notice_row(connection, scope, recall_id, lock=False),
                    )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay_again = self._replay(connection, context, "assign_tasks", key, digest)
            if replay_again is None and notice_view is not None:
                self._remember(
                    connection,
                    context,
                    operation="assign_tasks",
                    key=key,
                    digest=digest,
                    resource_id=recall_id,
                    version=notice_view.version,
                    response=notice_view.model_dump(mode="json"),
                )
        assert notice_view is not None
        return notice_view

    def record_disposal(
        self,
        context: TrustedExecutionContext,
        task_id: str,
        body: DisposalRecordInput,
        key: str,
    ) -> NoticeView:
        self._require_action(context, "recall.disposal.record")
        digest = parameter_digest({"task_id": task_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "record_disposal", key, digest)
            if replay is not None:
                return NoticeView.model_validate(replay)
            task_row = (
                connection.execute(
                    select(store.store_task)
                    .where(
                        store.store_task.c.environment_id == scope["environment"],
                        store.store_task.c.organization_id == scope["organization"],
                        store.store_task.c.task_id == task_id,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if task_row is None:
                raise RecallFailure(
                    404, RecallFailureCode.UNAVAILABLE.value, "当前范围没有对应门店处置任务"
                )
            recall_id = str(task_row["recall_id"])
            notice_row = self._notice_row(connection, scope, recall_id, lock=True)
            if not bool(notice_row["scope_confirmed"]):
                raise RecallFailure(
                    409,
                    RecallFailureCode.SCOPE_NOT_CONFIRMED.value,
                    "召回范围尚未确认，不能记录最终处置",
                )
            disposal_ref = (
                body.source_disposal_ref
                if body.source_disposal_ref
                else f"WMS-DSP-{now:%y%m%d}-{int(now.timestamp()) % 100000:05d}"
            )
            connection.execute(
                store.store_task.update()
                .where(
                    store.store_task.c.environment_id == scope["environment"],
                    store.store_task.c.organization_id == scope["organization"],
                    store.store_task.c.task_id == task_id,
                )
                .values(
                    disposed_qty=body.disposed_qty,
                    quarantined_qty=body.quarantined_qty,
                    acceptance_status="Disposed",
                    disposal_status="Disposed",
                    source_disposal_ref=disposal_ref,
                    evidence_note=body.evidence_note,
                    updated_at=now,
                )
            )
            all_tasks = (
                connection.execute(
                    select(store.store_task).where(
                        store.store_task.c.environment_id == scope["environment"],
                        store.store_task.c.organization_id == scope["organization"],
                        store.store_task.c.recall_id == recall_id,
                    )
                )
                .mappings()
                .all()
            )
            all_disposed = all(str(item["disposal_status"]) == "Disposed" for item in all_tasks)
            next_status = (
                NoticeStatus.COMPLETED
                if all_disposed and not bool(notice_row["has_trace_gap"])
                else NoticeStatus.PARTIALLY_DISPOSED
            )
            version = int(notice_row["version"]) + 1
            connection.execute(
                store.notice.update()
                .where(
                    store.notice.c.environment_id == scope["environment"],
                    store.notice.c.organization_id == scope["organization"],
                    store.notice.c.recall_id == recall_id,
                )
                .values(status=next_status.value, version=version, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(task_id),
                event_type="recall.disposal.recorded",
                object_ref=f"recall.task:{task_id}",
                object_version=version,
                evidence=[disposal_ref, body.evidence_note],
            )
            view = self._notice_view(
                connection, scope, self._notice_row(connection, scope, recall_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="record_disposal",
                key=key,
                digest=digest,
                resource_id=task_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def analyze_notice(self, context: TrustedExecutionContext, recall_id: str) -> RecallAnalyzeView:
        self._require_action(context, "recall.notice.read")
        notice_view = self.get_notice(context, recall_id)
        if self.scope_analyzer is None:
            raise RecallFailure(
                503,
                RecallFailureCode.MODEL_UNAVAILABLE.value,
                "真实大模型通道未就绪，无法生成召回证据分析",
            )
        result = self.scope_analyzer(context, notice_view)
        raw_gaps = result.get("unresolved_gaps")
        gaps = (
            [str(item) for item in raw_gaps]
            if isinstance(raw_gaps, list)
            else ([notice_view.trace_gap_detail] if notice_view.has_trace_gap else [])
        )
        return RecallAnalyzeView(
            recall_id=recall_id,
            summary=str(result["summary"]),
            unresolved_gaps=gaps,
            model_run_id=(
                str(result["model_run_id"]) if result.get("model_run_id") is not None else None
            ),
            model_call_id=(
                str(result["model_call_id"]) if result.get("model_call_id") is not None else None
            ),
            model_version=(
                str(result["model_version"]) if result.get("model_version") is not None else None
            ),
        )


def seed_reference_data(
    engine: Engine,
    environment_id: UUID,
    organization_id: UUID,
    *,
    actor_id: UUID,
) -> None:
    now = datetime.now(UTC)
    environment = str(environment_id)
    organization = str(organization_id)
    scope = {"environment_id": environment, "organization_id": organization}
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment_id,true),"
                "set_config('senly.organization_id',:organization_id,true)"
            ),
            scope,
        )
        existing = int(
            connection.execute(
                select(func.count())
                .select_from(store.notice)
                .where(
                    store.notice.c.environment_id == environment,
                    store.notice.c.organization_id == organization,
                )
            ).scalar_one()
        )
        if existing > 0:
            return
        notices = [
            (
                "QC-202611-008",
                "v1.0",
                "医用外科口罩",
                "SKU-MASK-001",
                "LOT-260912",
                False,
                "已核对仓库与门店调拨单，流向闭环完整",
                NoticeStatus.PENDING_SCOPE.value,
                [
                    ("STORE-GZ-01", "广州天河中心店", "王静", 120),
                    ("STORE-GZ-02", "广州越秀北京路店", "周敏", 80),
                ],
            ),
            (
                "QC-V4-011",
                "v1.0",
                "阿莫西林胶囊",
                "SKU-AMX-011",
                "LOT-260805",
                True,
                "存在 1 笔在途配送流向未核查，禁止关闭范围",
                NoticeStatus.PENDING_SCOPE.value,
                [
                    ("STORE-SZ-01", "深圳南山店", "陈嘉宁", 60),
                ],
            ),
            (
                "QC-V4-012",
                "v1.0",
                "生理盐水注射液",
                "SKU-SAL-012",
                "LOT-260718",
                False,
                "全部分销流向已核实",
                NoticeStatus.SCOPE_CONFIRMED.value,
                [
                    ("STORE-FS-01", "佛山禅城店", "李晓晴", 40),
                ],
            ),
        ]
        for (
            number,
            version_str,
            product_name,
            sku,
            batch,
            has_gap,
            gap_detail,
            status,
            stores,
        ) in notices:
            recall_id = str(store.new_id())
            confirmed = status != NoticeStatus.PENDING_SCOPE.value
            connection.execute(
                store.notice.insert().values(
                    **scope,
                    recall_id=recall_id,
                    recall_number=number,
                    notice_version=version_str,
                    product_name=product_name,
                    sku=sku,
                    batch_number=batch,
                    affected_store_count=len(stores),
                    has_trace_gap=has_gap,
                    trace_gap_detail=gap_detail,
                    scope_confirmed=confirmed,
                    scope_confirmed_by="SIMULATED质量复核" if confirmed else None,
                    scope_confirmed_at=now if confirmed else None,
                    scope_confirm_basis="已核对源通知与门店流向" if confirmed else None,
                    status=status,
                    version=1,
                    created_at=now,
                    updated_at=now,
                    created_by=str(actor_id),
                )
            )
            for store_id, store_name, assignee, target_qty in stores:
                connection.execute(
                    store.store_task.insert().values(
                        **scope,
                        task_id=str(store.new_id()),
                        recall_id=recall_id,
                        store_id=store_id,
                        store_name=store_name,
                        assignee_id=str(actor_id),
                        assignee_name=assignee,
                        target_qty=target_qty,
                        disposed_qty=0,
                        quarantined_qty=0,
                        acceptance_status="Pending",
                        disposal_status="Pending",
                        deadline_at="2026-11-30 18:00",
                        requirement=f"仅处理 {batch}，按实盘数量、隔离数量和处置证据分别回传。",
                        updated_at=now,
                    )
                )

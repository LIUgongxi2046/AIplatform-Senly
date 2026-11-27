from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, NamedTuple
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import func, or_, select, text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.opportunities import store
from senly.opportunities.models import (
    EvidenceCreateInput,
    EvidencePage,
    EvidenceState,
    EvidenceView,
    ExitCreateInput,
    ExitPage,
    ExitReceiptInput,
    ExitState,
    ExitView,
    HistoryEntry,
    HistoryPage,
    RequestAcceptanceInput,
    RequestCancelInput,
    RequestCreateInput,
    RequestCriterion,
    RequestPatchInput,
    RequestStatus,
    RequestTimelineEntry,
    RequestTransitionInput,
    RequestVersionView,
    ReviewCreateInput,
    ReviewDecision,
    ReviewView,
    RoadmapCreateInput,
    RoadmapPage,
    RoadmapView,
    SceneCreateInput,
    ScenePage,
    SceneView,
    ScoreCreateInput,
    ScorePage,
    ScoreView,
    ServiceRequestPage,
    ServiceRequestSummary,
    ServiceRequestView,
)

STATUS_LABELS = {
    RequestStatus.DRAFT: "草稿",
    RequestStatus.PENDING_MATERIAL: "待补充",
    RequestStatus.EVALUATING: "评估中",
    RequestStatus.DEVELOPING: "开发中",
    RequestStatus.AWAITING_ACCEPTANCE: "待我验收",
    RequestStatus.DELIVERED: "已交付",
    RequestStatus.ON_HOLD: "暂缓",
    RequestStatus.CANCELLED: "已取消",
}
TERMINAL = {RequestStatus.DELIVERED, RequestStatus.CANCELLED}
ALLOWED_TRANSITIONS: dict[RequestStatus, set[RequestStatus]] = {
    RequestStatus.DRAFT: {RequestStatus.EVALUATING, RequestStatus.CANCELLED},
    RequestStatus.PENDING_MATERIAL: {RequestStatus.EVALUATING, RequestStatus.CANCELLED},
    RequestStatus.EVALUATING: {
        RequestStatus.DEVELOPING,
        RequestStatus.PENDING_MATERIAL,
        RequestStatus.ON_HOLD,
        RequestStatus.CANCELLED,
    },
    RequestStatus.DEVELOPING: {
        RequestStatus.AWAITING_ACCEPTANCE,
        RequestStatus.PENDING_MATERIAL,
        RequestStatus.ON_HOLD,
        RequestStatus.CANCELLED,
    },
    RequestStatus.AWAITING_ACCEPTANCE: {
        RequestStatus.DELIVERED,
        RequestStatus.DEVELOPING,
        RequestStatus.CANCELLED,
    },
    RequestStatus.ON_HOLD: {
        RequestStatus.EVALUATING,
        RequestStatus.DEVELOPING,
        RequestStatus.CANCELLED,
    },
    RequestStatus.DELIVERED: set(),
    RequestStatus.CANCELLED: set(),
}
READINESS_LABELS = {
    None: "未准入",
    "APPROVED": "已准入",
    "PENDING_EVIDENCE": "待补证据",
    "PENDING_REVIEW": "待评审",
    "REJECTED": "未通过",
}
EXIT_LABELS = {
    ExitState.PENDING_HANDOFF: "等待退出交接",
    ExitState.COMPLETED: "退出完成",
    ExitState.CANCELLED: "退出已取消",
}
REVIEW_LABELS = {
    ReviewDecision.CONTINUE: "继续",
    ReviewDecision.REQUEST_CHANGES: "补充材料",
    ReviewDecision.DEFER: "暂缓",
    ReviewDecision.REJECT: "退出",
}
EVIDENCE_LABELS = {
    EvidenceState.PENDING: "待核查",
    EvidenceState.VERIFIED: "已核查",
    EvidenceState.STALE: "已过期",
}


class OpportunityFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class ReadinessSnapshot(NamedTuple):
    decision: str
    missing: tuple[str, ...] = ()


class ExitAuthorityResult(NamedTuple):
    stop_completed: bool
    open_items_received: bool


ReadinessReader = Callable[
    [TrustedExecutionContext, UUID, str | None], ReadinessSnapshot | None
]
ReadinessMatch = Callable[[TrustedExecutionContext, UUID, UUID], bool]
ExitAuthority = Callable[
    [TrustedExecutionContext, UUID, UUID], ExitAuthorityResult
]
PrincipalName = Callable[[UUID], str | None]


class Opportunities:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: PrincipalName | None = None,
        readiness_reader: ReadinessReader | None = None,
        readiness_match: ReadinessMatch | None = None,
        exit_authority: ExitAuthority | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name
        self.readiness_reader = readiness_reader
        self.readiness_match = readiness_match
        self.exit_authority = exit_authority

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
            raise OpportunityFailure(
                503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效"
            )
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise OpportunityFailure(
                403, "OPPORTUNITY_SCOPE_DENIED", "当前请求超出授权动作"
            )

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
            raise OpportunityFailure(
                409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化"
            )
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

    def _name_for(
        self,
        principal_id: UUID,
        *,
        fallback: str | None = None,
    ) -> str:
        if self.principal_name is not None:
            name = self.principal_name(principal_id)
            if name is not None and name.strip():
                return name
        if fallback is not None and fallback.strip():
            return fallback
        raise OpportunityFailure(
            422, "PRINCIPAL_NAME_UNAVAILABLE", "当前范围无法确认人员姓名"
        )

    def _readiness_for(
        self,
        context: TrustedExecutionContext,
        readiness_ref: str | None,
        readiness_revision: str | None,
    ) -> tuple[str, str, list[str]]:
        if readiness_ref is None:
            return (
                "PENDING_EVIDENCE",
                "未准入",
                ["尚未引用 FR27 当前准入记录"],
            )
        if self.readiness_reader is None:
            return (
                "REFERENCE_ONLY",
                "已引用准入记录（待核验）",
                ["FR27 当前准入记录尚未接入，不能判定为已准入"],
            )
        snapshot = self.readiness_reader(
            context, UUID(readiness_ref), readiness_revision
        )
        if snapshot is None:
            return (
                "REFERENCE_ONLY",
                "已引用准入记录（待核验）",
                ["引用的 FR27 准入记录不存在或不在当前范围"],
            )
        if snapshot.decision not in READINESS_LABELS:
            raise OpportunityFailure(
                503, "READINESS_STATE_INVALID", "FR27 返回的准入状态无效"
            )
        return (
            snapshot.decision,
            READINESS_LABELS[snapshot.decision],
            list(snapshot.missing),
        )

    def _request_versions(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        request_id: UUID,
    ) -> list[RequestVersionView]:
        rows = (
            connection.execute(
                select(store.service_request_revision)
                .where(
                    store.service_request_revision.c.environment_id
                    == str(context.environment_id),
                    store.service_request_revision.c.organization_id
                    == str(context.organization_id),
                    store.service_request_revision.c.request_id == str(request_id),
                )
                .order_by(store.service_request_revision.c.revision.asc())
            )
            .mappings()
            .all()
        )
        return [
            RequestVersionView(
                revision=str(row["revision"]),
                status=RequestStatus(row["status"]),
                status_label=STATUS_LABELS[RequestStatus(row["status"])],
                goal=row["goal"],
                acceptance=row["acceptance"],
                attachments=list(row["attachments"]),
                created_at=self._time(row["created_at"]),
                created_by=self._uuid(row["created_by"]),
            )
            for row in rows
        ]

    def _next_request_revision(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        request_id: UUID,
    ) -> int:
        current = connection.execute(
            select(
                func.coalesce(func.max(store.service_request_revision.c.revision), 0)
            ).where(
                store.service_request_revision.c.environment_id
                == str(context.environment_id),
                store.service_request_revision.c.organization_id
                == str(context.organization_id),
                store.service_request_revision.c.request_id == str(request_id),
            )
        ).scalar_one()
        return int(current) + 1

    def _request_view(
        self,
        connection: Connection,
        row: RowMapping,
        context: TrustedExecutionContext,
    ) -> ServiceRequestView:
        status = RequestStatus(row["status"])
        return ServiceRequestView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            request_id=self._uuid(row["request_id"]),
            request_number=row["request_number"],
            version=str(row["version"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            updated_at=self._time(row["updated_at"]),
            title=row["title"],
            system=row["system"],
            scope=row["scope"],
            goal=row["goal"],
            acceptance=row["acceptance"],
            due_date=row["due_date"].isoformat(),
            department=row["department"],
            owner_id=self._uuid(row["owner_id"]),
            owner_name=row["owner_name"],
            assignee_id=None if row["assignee_id"] is None else self._uuid(row["assignee_id"]),
            assignee_name=row["assignee_name"],
            status=status,
            status_label=STATUS_LABELS[status],
            attachments=list(row["attachments"]),
            criteria=[RequestCriterion.model_validate(item) for item in row["criteria"]],
            timeline=[
                RequestTimelineEntry.model_validate(item) for item in row["timeline"]
            ],
            versions=self._request_versions(
                connection, context, self._uuid(row["request_id"])
            ),
            can_supplement=status
            in {
                RequestStatus.DRAFT,
                RequestStatus.PENDING_MATERIAL,
                RequestStatus.EVALUATING,
            },
            can_accept=status is RequestStatus.AWAITING_ACCEPTANCE,
            can_cancel=status not in TERMINAL,
        )

    def _request_row(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        request_id: UUID,
        *,
        for_update: bool = False,
    ) -> RowMapping:
        statement = select(store.service_request).where(
            store.service_request.c.environment_id == str(context.environment_id),
            store.service_request.c.organization_id == str(context.organization_id),
            store.service_request.c.request_id == str(request_id),
        )
        if for_update:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise OpportunityFailure(
                404, "SERVICE_REQUEST_UNAVAILABLE", "当前范围没有对应需求"
            )
        return row

    def _check_request_access(
        self, context: TrustedExecutionContext, row: RowMapping, manage: bool = False
    ) -> None:
        if manage:
            return
        if str(row["owner_id"]) != str(context.executor_id):
            raise OpportunityFailure(
                403,
                "SERVICE_REQUEST_OWNER_REQUIRED",
                "仅需求提交人可以执行该操作",
            )

    def _next_request_number(self, connection: Connection, context: TrustedExecutionContext) -> str:
        month = datetime.now(UTC).strftime("%Y%m")
        lock = f"opportunities-request-{context.environment_id}-{context.organization_id}-{month}"
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": lock})
        count = connection.execute(
            select(func.count())
            .select_from(store.service_request)
            .where(
                store.service_request.c.environment_id == str(context.environment_id),
                store.service_request.c.organization_id == str(context.organization_id),
                store.service_request.c.request_number.like(f"REQ-{month}-%"),
            )
        ).scalar_one()
        return f"REQ-{month}-{count + 1:04d}"

    def list_requests(
        self,
        context: TrustedExecutionContext,
        *,
        status: RequestStatus | None,
        query: str | None,
        offset: int,
        limit: int,
        organization_scope: bool,
    ) -> ServiceRequestPage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = select(store.service_request).where(
                store.service_request.c.environment_id == str(context.environment_id),
                store.service_request.c.organization_id == str(context.organization_id),
            )
            if not organization_scope:
                statement = statement.where(
                    store.service_request.c.owner_id == str(context.executor_id)
                )
            if status is not None:
                statement = statement.where(store.service_request.c.status == status.value)
            if query:
                pattern = f"%{query.strip()}%"
                statement = statement.where(
                    or_(
                        store.service_request.c.title.ilike(pattern),
                        store.service_request.c.request_number.ilike(pattern),
                        store.service_request.c.system.ilike(pattern),
                    )
                )
            total = connection.execute(
                select(func.count()).select_from(statement.subquery())
            ).scalar_one()
            rows = (
                connection.execute(
                    statement.order_by(store.service_request.c.updated_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            next_cursor = str(offset + limit) if offset + limit < total else None
            return ServiceRequestPage(
                items=[self._request_view(connection, row, context) for row in rows],
                next_cursor=next_cursor,
                total=total,
                as_of=datetime.now(UTC),
            )

    def request_summary(
        self, context: TrustedExecutionContext, *, organization_scope: bool
    ) -> ServiceRequestSummary:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = select(
                store.service_request.c.status,
                func.count().label("count"),
            ).where(
                store.service_request.c.environment_id == str(context.environment_id),
                store.service_request.c.organization_id == str(context.organization_id),
            )
            if not organization_scope:
                statement = statement.where(
                    store.service_request.c.owner_id == str(context.executor_id)
                )
            rows = connection.execute(
                statement.group_by(store.service_request.c.status)
            ).all()
            counts = {
                str(status): int(count) for status, count in rows
            }
            return ServiceRequestSummary(
                counts=counts,
                total=sum(counts.values()),
                as_of=datetime.now(UTC),
            )

    def get_request(
        self, context: TrustedExecutionContext, request_id: UUID, manage: bool = False
    ) -> ServiceRequestView:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            row = self._request_row(connection, context, request_id)
            self._check_request_access(context, row, manage)
            return self._request_view(connection, row, context)

    def create_request(
        self,
        context: TrustedExecutionContext,
        body: RequestCreateInput,
        key: str,
        actor_name: str,
    ) -> ServiceRequestView:
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "createServiceRequest", key, digest)
            if prior is not None:
                return ServiceRequestView.model_validate(prior)
            now = datetime.now(UTC)
            request_id = store.new_id()
            number = self._next_request_number(connection, context)
            status = (
                RequestStatus.DRAFT
                if body.intent == "draft"
                else RequestStatus.EVALUATING
            )
            criteria = [
                RequestCriterion(label=label, checked=False)
                for label in (
                    body.criteria
                    or [
                        "正常与异常样例符合业务口径",
                        "输出可追溯到对应资料和版本",
                        "权限、未知回执与人工处理符合约定",
                        "接收岗位与使用说明已确认",
                    ]
                )
            ]
            timeline = [
                RequestTimelineEntry(
                    at=now,
                    actor_id=context.executor_id,
                    actor_name=actor_name,
                    title="保存草稿" if status is RequestStatus.DRAFT else "提交需求",
                    note=body.goal,
                    status=status,
                )
            ]
            connection.execute(
                store.service_request.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    request_id=str(request_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    request_number=number,
                    title=body.title,
                    system=body.system,
                    scope=body.scope,
                    goal=body.goal,
                    acceptance=body.acceptance,
                    due_date=date.fromisoformat(body.due_date),
                    department=body.department,
                    owner_id=str(context.executor_id),
                    owner_name=actor_name,
                    assignee_id=None,
                    assignee_name=None,
                    status=status.value,
                    attachments=body.attachments,
                    criteria=[item.model_dump(mode="json") for item in criteria],
                    timeline=[item.model_dump(mode="json") for item in timeline],
                )
            )
            connection.execute(
                store.service_request_revision.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    request_id=str(request_id),
                    revision=1,
                    status=status.value,
                    goal=body.goal,
                    acceptance=body.acceptance,
                    attachments=body.attachments,
                    criteria=[item.model_dump(mode="json") for item in criteria],
                    created_at=now,
                    created_by=str(context.executor_id),
                )
            )
            row = self._request_row(connection, context, request_id)
            view = self._request_view(connection, row, context)
            self._audit(
                connection,
                context,
                resource_id=request_id,
                event_type="createServiceRequest",
                object_ref=f"urn:senly:opportunities:service-request:{request_id}",
                object_version=1,
                evidence=[*body.criteria],
            )
            self._remember(
                connection,
                context,
                operation="createServiceRequest",
                key=key,
                digest=digest,
                resource_id=request_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def patch_request(
        self,
        context: TrustedExecutionContext,
        request_id: UUID,
        body: RequestPatchInput,
        expected: str | None,
        key: str,
        actor_name: str,
    ) -> ServiceRequestView:
        digest = parameter_digest(
            {"request": str(request_id), "body": body.model_dump(mode="json")}
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "supplementServiceRequest", key, digest)
            if prior is not None:
                return ServiceRequestView.model_validate(prior)
            current = self._request_row(connection, context, request_id, for_update=True)
            self._check_request_access(context, current)
            if expected is not None and expected != str(current["version"]):
                raise OpportunityFailure(
                    412,
                    "SERVICE_REQUEST_VERSION_CONFLICT",
                    "需求版本已经变化",
                )
            status = RequestStatus(current["status"])
            if status not in {
                RequestStatus.DRAFT,
                RequestStatus.PENDING_MATERIAL,
                RequestStatus.EVALUATING,
            }:
                raise OpportunityFailure(
                    409,
                    "SERVICE_REQUEST_STATE_CONFLICT",
                    "当前状态不能补充材料",
                )
            now = datetime.now(UTC)
            next_status = (
                RequestStatus.DRAFT
                if body.intent == "draft"
                else RequestStatus.EVALUATING
            )
            timeline = list(current["timeline"])
            timeline.append(
                RequestTimelineEntry(
                    at=now,
                    actor_id=context.executor_id,
                    actor_name=actor_name,
                    title=(
                        "保存草稿"
                        if next_status is RequestStatus.DRAFT
                        else "提交补充材料"
                    ),
                    note=body.goal,
                    status=next_status,
                ).model_dump(mode="json")
            )
            version = int(current["version"]) + 1
            connection.execute(
                store.service_request.update()
                .where(
                    store.service_request.c.environment_id == str(context.environment_id),
                    store.service_request.c.organization_id == str(context.organization_id),
                    store.service_request.c.request_id == str(request_id),
                )
                .values(
                    title=body.title,
                    system=body.system,
                    scope=body.scope,
                    goal=body.goal,
                    acceptance=body.acceptance,
                    due_date=date.fromisoformat(body.due_date),
                    attachments=body.attachments,
                    status=next_status.value,
                    timeline=timeline,
                    version=version,
                    updated_at=now,
                )
            )
            revision = self._next_request_revision(connection, context, request_id)
            connection.execute(
                store.service_request_revision.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    request_id=str(request_id),
                    revision=revision,
                    status=next_status.value,
                    goal=body.goal,
                    acceptance=body.acceptance,
                    attachments=body.attachments,
                    criteria=list(current["criteria"]),
                    created_at=now,
                    created_by=str(context.executor_id),
                )
            )
            view = self._request_view(
                connection, self._request_row(connection, context, request_id), context
            )
            self._audit(
                connection,
                context,
                resource_id=request_id,
                event_type="supplementServiceRequest",
                object_ref=f"urn:senly:opportunities:service-request:{request_id}",
                object_version=version,
                evidence=[body.goal],
            )
            self._remember(
                connection,
                context,
                operation="supplementServiceRequest",
                key=key,
                digest=digest,
                resource_id=request_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def transition_request(
        self,
        context: TrustedExecutionContext,
        request_id: UUID,
        body: RequestTransitionInput,
        expected: str | None,
        key: str,
        actor_name: str,
    ) -> ServiceRequestView:
        self._require_action(context, "service_request.manage")
        digest = parameter_digest(
            {
                "request": str(request_id),
                "body": body.model_dump(mode="json"),
                "expected": expected,
            }
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "transitionServiceRequest", key, digest)
            if prior is not None:
                return ServiceRequestView.model_validate(prior)
            current = self._request_row(connection, context, request_id, for_update=True)
            if expected is not None and expected != str(current["version"]):
                raise OpportunityFailure(
                    412,
                    "SERVICE_REQUEST_VERSION_CONFLICT",
                    "需求版本已经变化",
                )
            status = RequestStatus(current["status"])
            if body.status not in ALLOWED_TRANSITIONS[status]:
                raise OpportunityFailure(
                    409,
                    "SERVICE_REQUEST_STATE_CONFLICT",
                    "需求状态不能执行该处理",
                )
            if body.status in {
                RequestStatus.DEVELOPING,
                RequestStatus.AWAITING_ACCEPTANCE,
            }:
                if body.assignee_id is None and current["assignee_id"] is None:
                    raise OpportunityFailure(
                        422,
                        "SERVICE_REQUEST_ASSIGNEE_REQUIRED",
                        "进入处理前需要责任人",
                    )
            assignee_id = (
                str(body.assignee_id)
                if body.assignee_id is not None
                else current["assignee_id"]
            )
            if assignee_id == current["assignee_id"]:
                assignee_name = current["assignee_name"]
            elif assignee_id is None:
                assignee_name = None
            else:
                assignee_name = self._name_for(UUID(assignee_id))
            now = datetime.now(UTC)
            timeline = list(current["timeline"])
            timeline.append(
                RequestTimelineEntry(
                    at=now,
                    actor_id=context.executor_id,
                    actor_name=actor_name,
                    title=STATUS_LABELS[body.status],
                    note=body.note,
                    status=body.status,
                ).model_dump(mode="json")
            )
            version = int(current["version"]) + 1
            connection.execute(
                store.service_request.update()
                .where(
                    store.service_request.c.environment_id == str(context.environment_id),
                    store.service_request.c.organization_id == str(context.organization_id),
                    store.service_request.c.request_id == str(request_id),
                )
                .values(
                    status=body.status.value,
                    assignee_id=assignee_id,
                    assignee_name=assignee_name,
                    timeline=timeline,
                    version=version,
                    updated_at=now,
                )
            )
            view = self._request_view(
                connection, self._request_row(connection, context, request_id), context
            )
            self._audit(
                connection,
                context,
                resource_id=request_id,
                event_type="transitionServiceRequest",
                object_ref=f"urn:senly:opportunities:service-request:{request_id}",
                object_version=version,
                evidence=[body.note],
            )
            self._remember(
                connection,
                context,
                operation="transitionServiceRequest",
                key=key,
                digest=digest,
                resource_id=request_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def accept_request(
        self,
        context: TrustedExecutionContext,
        request_id: UUID,
        body: RequestAcceptanceInput,
        expected: str | None,
        key: str,
        actor_name: str,
    ) -> ServiceRequestView:
        digest = parameter_digest(
            {
                "request": str(request_id),
                "body": body.model_dump(mode="json"),
                "expected": expected,
            }
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "acceptServiceRequest", key, digest)
            if prior is not None:
                return ServiceRequestView.model_validate(prior)
            current = self._request_row(connection, context, request_id, for_update=True)
            self._check_request_access(context, current)
            if expected is not None and expected != str(current["version"]):
                raise OpportunityFailure(
                    412,
                    "SERVICE_REQUEST_VERSION_CONFLICT",
                    "需求版本已经变化",
                )
            if (
                RequestStatus(current["status"])
                is not RequestStatus.AWAITING_ACCEPTANCE
            ):
                raise OpportunityFailure(
                    409,
                    "SERVICE_REQUEST_STATE_CONFLICT",
                    "需求尚未进入待验收状态",
                )
            criteria = [
                RequestCriterion.model_validate(item)
                for item in current["criteria"]
            ]
            if body.decision == "accept" and (
                len(body.criteria) != len(criteria) or not all(body.criteria)
            ):
                raise OpportunityFailure(
                    422,
                    "SERVICE_REQUEST_CRITERIA_INCOMPLETE",
                    "请逐项核对全部验收条件",
                )
            now = datetime.now(UTC)
            next_status = (
                RequestStatus.DELIVERED
                if body.decision == "accept"
                else RequestStatus.DEVELOPING
            )
            updated_criteria = [
                RequestCriterion(
                    label=item.label,
                    checked=body.criteria[index] if index < len(body.criteria) else item.checked,
                )
                for index, item in enumerate(criteria)
            ]
            timeline = list(current["timeline"])
            timeline.append(
                RequestTimelineEntry(
                    at=now,
                    actor_id=context.executor_id,
                    actor_name=actor_name,
                    title=(
                        "业务验收通过"
                        if body.decision == "accept"
                        else "退回继续修改"
                    ),
                    note=body.note,
                    status=next_status,
                ).model_dump(mode="json")
            )
            version = int(current["version"]) + 1
            connection.execute(
                store.service_request.update()
                .where(
                    store.service_request.c.environment_id == str(context.environment_id),
                    store.service_request.c.organization_id == str(context.organization_id),
                    store.service_request.c.request_id == str(request_id),
                )
                .values(
                    status=next_status.value,
                    criteria=[item.model_dump(mode="json") for item in updated_criteria],
                    timeline=timeline,
                    version=version,
                    updated_at=now,
                )
            )
            view = self._request_view(
                connection, self._request_row(connection, context, request_id), context
            )
            self._audit(
                connection,
                context,
                resource_id=request_id,
                event_type="acceptServiceRequest",
                object_ref=f"urn:senly:opportunities:service-request:{request_id}",
                object_version=version,
                evidence=[body.note],
            )
            self._remember(
                connection,
                context,
                operation="acceptServiceRequest",
                key=key,
                digest=digest,
                resource_id=request_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def cancel_request(
        self,
        context: TrustedExecutionContext,
        request_id: UUID,
        body: RequestCancelInput,
        expected: str | None,
        key: str,
        actor_name: str,
        manage: bool,
    ) -> ServiceRequestView:
        digest = parameter_digest(
            {
                "request": str(request_id),
                "body": body.model_dump(mode="json"),
                "expected": expected,
            }
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "cancelServiceRequest", key, digest)
            if prior is not None:
                return ServiceRequestView.model_validate(prior)
            current = self._request_row(connection, context, request_id, for_update=True)
            self._check_request_access(context, current, manage)
            if expected is not None and expected != str(current["version"]):
                raise OpportunityFailure(
                    412,
                    "SERVICE_REQUEST_VERSION_CONFLICT",
                    "需求版本已经变化",
                )
            if RequestStatus(current["status"]) in TERMINAL:
                raise OpportunityFailure(
                    409,
                    "SERVICE_REQUEST_STATE_CONFLICT",
                    "已结束需求不能取消",
                )
            now = datetime.now(UTC)
            timeline = list(current["timeline"])
            timeline.append(
                RequestTimelineEntry(
                    at=now,
                    actor_id=context.executor_id,
                    actor_name=actor_name,
                    title="需求已取消",
                    note=body.reason,
                    status=RequestStatus.CANCELLED,
                ).model_dump(mode="json")
            )
            version = int(current["version"]) + 1
            connection.execute(
                store.service_request.update()
                .where(
                    store.service_request.c.environment_id == str(context.environment_id),
                    store.service_request.c.organization_id == str(context.organization_id),
                    store.service_request.c.request_id == str(request_id),
                )
                .values(
                    status=RequestStatus.CANCELLED.value,
                    timeline=timeline,
                    version=version,
                    updated_at=now,
                )
            )
            view = self._request_view(
                connection, self._request_row(connection, context, request_id), context
            )
            self._audit(
                connection,
                context,
                resource_id=request_id,
                event_type="cancelServiceRequest",
                object_ref=f"urn:senly:opportunities:service-request:{request_id}",
                object_version=version,
                evidence=[body.reason],
            )
            self._remember(
                connection,
                context,
                operation="cancelServiceRequest",
                key=key,
                digest=digest,
                resource_id=request_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def _scene_view(self, row: RowMapping, context: TrustedExecutionContext) -> SceneView:
        readiness_ref = row["readiness_ref"]
        readiness_state, readiness_label, readiness_missing = self._readiness_for(
            context,
            None if readiness_ref is None else str(readiness_ref),
            None
            if row["readiness_revision"] is None
            else str(row["readiness_revision"]),
        )
        return SceneView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            scene_id=self._uuid(row["scene_id"]),
            version=str(row["version"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            updated_at=self._time(row["updated_at"]),
            title=row["title"],
            domain=row["domain"],
            owner_id=self._uuid(row["owner_id"]),
            owner_name=row["owner_name"],
            system=row["system"],
            scope=row["scope"],
            objective=row["objective"],
            status=row["status"],
            status_label={
                "Preparing": "准备中",
                "Verifying": "验证中",
                "Reviewing": "评审中",
                "Operating": "运营中",
                "Exited": "已退出",
            }.get(str(row["status"]), str(row["status"])),
            readiness_ref=None if readiness_ref is None else self._uuid(readiness_ref),
            readiness_revision=None
            if row["readiness_revision"] is None
            else str(row["readiness_revision"]),
            readiness_state=readiness_state,
            readiness_label=readiness_label,
            readiness_missing=readiness_missing,
            value_record_ref=None
            if row["value_record_ref"] is None
            else self._uuid(row["value_record_ref"]),
            latest_score=None if row["latest_score"] is None else str(row["latest_score"]),
            evidence_refs=list(row["evidence_refs"]),
            dependencies=list(row["dependencies"]),
            criteria=[store_criterion for store_criterion in row["criteria"]],
            budget=None if row["budget"] is None else str(row["budget"]),
            published_version=row["published_version"],
            can_manage=context.action == "opportunity.manage",
        )

    def _scene_row(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        scene_id: UUID,
        *,
        for_update: bool = False,
    ) -> RowMapping:
        statement = select(store.planning_scene).where(
            store.planning_scene.c.environment_id == str(context.environment_id),
            store.planning_scene.c.organization_id == str(context.organization_id),
            store.planning_scene.c.scene_id == str(scene_id),
        )
        if for_update:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise OpportunityFailure(
                404, "SCENE_UNAVAILABLE", "当前范围没有对应建设场景"
            )
        return row

    def list_scenes(
        self,
        context: TrustedExecutionContext,
        *,
        query: str | None,
        offset: int,
        limit: int,
    ) -> ScenePage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = select(store.planning_scene).where(
                store.planning_scene.c.environment_id == str(context.environment_id),
                store.planning_scene.c.organization_id == str(context.organization_id),
            )
            if query:
                pattern = f"%{query.strip()}%"
                statement = statement.where(
                    or_(
                        store.planning_scene.c.title.ilike(pattern),
                        store.planning_scene.c.system.ilike(pattern),
                    )
                )
            total = connection.execute(
                select(func.count()).select_from(statement.subquery())
            ).scalar_one()
            rows = (
                connection.execute(
                    statement.order_by(store.planning_scene.c.updated_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            return ScenePage(
                items=[self._scene_view(row, context) for row in rows],
                next_cursor=str(offset + limit) if offset + limit < total else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def get_scene(self, context: TrustedExecutionContext, scene_id: UUID) -> SceneView:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            return self._scene_view(
                self._scene_row(connection, context, scene_id), context
            )

    def create_scene(
        self,
        context: TrustedExecutionContext,
        body: SceneCreateInput,
        key: str,
        actor_name: str,
    ) -> SceneView:
        self._require_action(context, "opportunity.manage")
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "createScene", key, digest)
            if prior is not None:
                return SceneView.model_validate(prior)
            now = datetime.now(UTC)
            scene_id = store.new_id()
            readiness_state, _, _ = self._readiness_for(
                context,
                None if body.readiness_ref is None else str(body.readiness_ref),
                body.readiness_revision,
            )
            status = "Operating" if readiness_state == "APPROVED" else "Preparing"
            owner_name = self._name_for(
                body.owner_id,
                fallback=actor_name if body.owner_id == context.executor_id else None,
            )
            connection.execute(
                store.planning_scene.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    scene_id=str(scene_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    title=body.title,
                    domain=body.domain,
                    owner_id=str(body.owner_id),
                    owner_name=owner_name,
                    system=body.system,
                    scope=body.scope,
                    objective=body.objective,
                    status=status,
                    readiness_ref=None
                    if body.readiness_ref is None
                    else str(body.readiness_ref),
                    readiness_revision=None
                    if body.readiness_revision is None
                    else int(body.readiness_revision),
                    value_record_ref=None
                    if body.value_record_ref is None
                    else str(body.value_record_ref),
                    latest_score=None,
                    evidence_refs=body.evidence_refs,
                    dependencies=body.dependencies,
                    criteria=[item.model_dump(mode="json") for item in body.criteria],
                    budget=None if body.budget is None else Decimal(body.budget),
                    published_version=body.published_version,
                )
            )
            view = self._scene_view(self._scene_row(connection, context, scene_id), context)
            self._audit(
                connection,
                context,
                resource_id=scene_id,
                event_type="createScene",
                object_ref=f"urn:senly:opportunities:scene:{scene_id}",
                object_version=1,
                evidence=body.evidence_refs,
            )
            self._remember(
                connection,
                context,
                operation="createScene",
                key=key,
                digest=digest,
                resource_id=scene_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def _evidence_view(self, row: RowMapping) -> EvidenceView:
        state = EvidenceState(row["state"])
        return EvidenceView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            evidence_id=self._uuid(row["evidence_id"]),
            version=str(row["version"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            scene_id=None if row["scene_id"] is None else self._uuid(row["scene_id"]),
            title=row["title"],
            source=row["source"],
            published_on=None
            if row["published_on"] is None
            else row["published_on"].isoformat(),
            checked_on=None
            if row["checked_on"] is None
            else row["checked_on"].isoformat(),
            version_label=row["version_label"],
            industry_fact=row["industry_fact"],
            limits=row["limits"],
            business_step=row["business_step"],
            locator=row["locator"],
            state=state,
            state_label=EVIDENCE_LABELS[state],
            note=row["note"],
        )

    def list_evidence(
        self,
        context: TrustedExecutionContext,
        *,
        scene_id: UUID | None,
        query: str | None,
        offset: int,
        limit: int,
    ) -> EvidencePage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = select(store.scene_evidence).where(
                store.scene_evidence.c.environment_id == str(context.environment_id),
                store.scene_evidence.c.organization_id == str(context.organization_id),
            )
            if scene_id is not None:
                statement = statement.where(store.scene_evidence.c.scene_id == str(scene_id))
            if query:
                pattern = f"%{query.strip()}%"
                statement = statement.where(
                    or_(
                        store.scene_evidence.c.title.ilike(pattern),
                        store.scene_evidence.c.source.ilike(pattern),
                    )
                )
            total = connection.execute(
                select(func.count()).select_from(statement.subquery())
            ).scalar_one()
            rows = (
                connection.execute(
                    statement.order_by(store.scene_evidence.c.checked_on.desc().nullslast())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            return EvidencePage(
                items=[self._evidence_view(row) for row in rows],
                next_cursor=str(offset + limit) if offset + limit < total else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def create_evidence(
        self,
        context: TrustedExecutionContext,
        body: EvidenceCreateInput,
        key: str,
    ) -> EvidenceView:
        self._require_action(context, "opportunity.manage")
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "createEvidence", key, digest)
            if prior is not None:
                return EvidenceView.model_validate(prior)
            if body.scene_id is not None:
                self._scene_row(connection, context, body.scene_id)
            if body.state is EvidenceState.VERIFIED and body.checked_on is None:
                raise OpportunityFailure(
                    422,
                    "EVIDENCE_CHECK_DATE_REQUIRED",
                    "已核查证据需要核查日期",
                )
            if body.state is EvidenceState.VERIFIED and body.published_on is None:
                raise OpportunityFailure(
                    422,
                    "EVIDENCE_PUBLISH_DATE_REQUIRED",
                    "已核查证据需要发布日期",
                )
            now = datetime.now(UTC)
            evidence_id = store.new_id()
            connection.execute(
                store.scene_evidence.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    evidence_id=str(evidence_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    scene_id=None if body.scene_id is None else str(body.scene_id),
                    title=body.title,
                    source=body.source,
                    published_on=None
                    if body.published_on is None
                    else date.fromisoformat(body.published_on),
                    checked_on=None
                    if body.checked_on is None
                    else date.fromisoformat(body.checked_on),
                    version_label=body.version_label,
                    industry_fact=body.industry_fact,
                    limits=body.limits,
                    business_step=body.business_step,
                    locator=body.locator,
                    state=body.state.value,
                    note=body.note,
                )
            )
            row = (
                connection.execute(
                    select(store.scene_evidence).where(
                        store.scene_evidence.c.evidence_id == str(evidence_id)
                    )
                )
                .mappings()
                .one()
            )
            view = self._evidence_view(row)
            self._audit(
                connection,
                context,
                resource_id=evidence_id,
                event_type="createEvidence",
                object_ref=f"urn:senly:opportunities:evidence:{evidence_id}",
                object_version=1,
                evidence=[body.locator, body.source],
            )
            self._remember(
                connection,
                context,
                operation="createEvidence",
                key=key,
                digest=digest,
                resource_id=evidence_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def _score_view(self, row: RowMapping) -> ScoreView:
        return ScoreView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            score_id=self._uuid(row["score_id"]),
            scene_id=self._uuid(row["scene_id"]),
            revision=str(row["revision"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            value_points=row["value_points"],
            data_points=row["data_points"],
            frequency_points=row["frequency_points"],
            delivery_points=row["delivery_points"],
            weighted_score=None
            if row["weighted_score"] is None
            else str(row["weighted_score"]),
            score_state=row["score_state"],
            readiness_ref=None
            if row["readiness_ref"] is None
            else self._uuid(row["readiness_ref"]),
            value_record_ref=None
            if row["value_record_ref"] is None
            else self._uuid(row["value_record_ref"]),
            evidence_refs=list(row["evidence_refs"]),
            reason=row["reason"],
            reviewer_id=self._uuid(row["reviewer_id"]),
        )

    def list_scores(
        self, context: TrustedExecutionContext, scene_id: UUID, offset: int, limit: int
    ) -> ScorePage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = select(store.scene_score).where(
                store.scene_score.c.environment_id == str(context.environment_id),
                store.scene_score.c.organization_id == str(context.organization_id),
                store.scene_score.c.scene_id == str(scene_id),
            )
            total = connection.execute(
                select(func.count()).select_from(statement.subquery())
            ).scalar_one()
            rows = (
                connection.execute(
                    statement.order_by(store.scene_score.c.revision.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            return ScorePage(
                items=[self._score_view(row) for row in rows],
                next_cursor=str(offset + limit) if offset + limit < total else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def create_score(
        self,
        context: TrustedExecutionContext,
        scene_id: UUID,
        body: ScoreCreateInput,
        expected: str | None,
        key: str,
    ) -> ScoreView:
        self._require_action(context, "opportunity.manage")
        if not body.verified:
            raise OpportunityFailure(
                422,
                "SCORE_VERIFICATION_REQUIRED",
                "需要确认已核对当前对象与结论",
            )
        values = [
            body.value_points,
            body.data_points,
            body.frequency_points,
            body.delivery_points,
        ]
        if any(value is None for value in values) and any(
            value is not None for value in values
        ):
            raise OpportunityFailure(
                422,
                "SCORE_UNKNOWN_INCOMPLETE",
                "未知评分需要整组保留为空",
            )
        state = "Known" if all(value is not None for value in values) else "Unknown"
        weighted = (
            Decimal(sum(value for value in values if value is not None))
            if state == "Known"
            else None
        )
        digest = parameter_digest(
            {
                "scene": str(scene_id),
                "body": body.model_dump(mode="json"),
                "expected": expected,
                "weighted": None if weighted is None else str(weighted),
            }
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "createScore", key, digest)
            if prior is not None:
                return ScoreView.model_validate(prior)
            scene = self._scene_row(connection, context, scene_id, for_update=True)
            if expected is not None and expected != str(scene["version"]):
                raise OpportunityFailure(412, "SCENE_VERSION_CONFLICT", "场景版本已经变化")
            now = datetime.now(UTC)
            revision = (
                connection.execute(
                    select(func.coalesce(func.max(store.scene_score.c.revision), 0)).where(
                        store.scene_score.c.environment_id == str(context.environment_id),
                        store.scene_score.c.organization_id == str(context.organization_id),
                        store.scene_score.c.scene_id == str(scene_id),
                    )
                ).scalar_one()
                + 1
            )
            score_id = store.new_id()
            connection.execute(
                store.scene_score.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    score_id=str(score_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    scene_id=str(scene_id),
                    revision=revision,
                    value_points=body.value_points,
                    data_points=body.data_points,
                    frequency_points=body.frequency_points,
                    delivery_points=body.delivery_points,
                    weighted_score=weighted,
                    score_state=state,
                    readiness_ref=scene["readiness_ref"],
                    value_record_ref=scene["value_record_ref"],
                    evidence_refs=body.evidence_refs,
                    reason=body.reason,
                    reviewer_id=str(context.executor_id),
                )
            )
            connection.execute(
                store.planning_scene.update()
                .where(
                    store.planning_scene.c.environment_id == str(context.environment_id),
                    store.planning_scene.c.organization_id == str(context.organization_id),
                    store.planning_scene.c.scene_id == str(scene_id),
                )
                .values(
                    latest_score=weighted,
                    version=int(scene["version"]) + 1,
                    updated_at=now,
                )
            )
            row = (
                connection.execute(
                    select(store.scene_score).where(
                        store.scene_score.c.score_id == str(score_id)
                    )
                )
                .mappings()
                .one()
            )
            view = self._score_view(row)
            self._audit(
                connection,
                context,
                resource_id=score_id,
                event_type="createScore",
                object_ref=f"urn:senly:opportunities:score:{score_id}",
                object_version=revision,
                evidence=body.evidence_refs,
            )
            self._remember(
                connection,
                context,
                operation="createScore",
                key=key,
                digest=digest,
                resource_id=score_id,
                version=revision,
                response=view.model_dump(mode="json"),
            )
            return view

    def _roadmap_view(self, row: RowMapping) -> RoadmapView:
        return RoadmapView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            roadmap_id=self._uuid(row["roadmap_id"]),
            scene_id=self._uuid(row["scene_id"]),
            revision=str(row["revision"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            near_term_goal=row["near_term_goal"],
            long_term_goal=row["long_term_goal"],
            priority=row["priority"],
            dependencies=list(row["dependencies"]),
            resources=list(row["resources"]),
            acceptance_conditions=row["acceptance_conditions"],
            receiver_id=self._uuid(row["receiver_id"]),
            receiver_name=row["receiver_name"],
            decision_version=row["decision_version"],
            evidence_refs=list(row["evidence_refs"]),
            reason=row["reason"],
        )

    def list_roadmaps(
        self, context: TrustedExecutionContext, scene_id: UUID, offset: int, limit: int
    ) -> RoadmapPage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = select(store.scene_roadmap).where(
                store.scene_roadmap.c.environment_id == str(context.environment_id),
                store.scene_roadmap.c.organization_id == str(context.organization_id),
                store.scene_roadmap.c.scene_id == str(scene_id),
            )
            total = connection.execute(
                select(func.count()).select_from(statement.subquery())
            ).scalar_one()
            rows = (
                connection.execute(
                    statement.order_by(store.scene_roadmap.c.revision.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            return RoadmapPage(
                items=[self._roadmap_view(row) for row in rows],
                next_cursor=str(offset + limit) if offset + limit < total else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def create_roadmap(
        self,
        context: TrustedExecutionContext,
        scene_id: UUID,
        body: RoadmapCreateInput,
        expected: str | None,
        key: str,
        actor_name: str,
    ) -> RoadmapView:
        self._require_action(context, "opportunity.manage")
        digest = parameter_digest(
            {
                "scene": str(scene_id),
                "body": body.model_dump(mode="json"),
                "expected": expected,
            }
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "createRoadmap", key, digest)
            if prior is not None:
                return RoadmapView.model_validate(prior)
            scene = self._scene_row(connection, context, scene_id, for_update=True)
            if expected is not None and expected != str(scene["version"]):
                raise OpportunityFailure(412, "SCENE_VERSION_CONFLICT", "场景版本已经变化")
            now = datetime.now(UTC)
            revision = (
                connection.execute(
                    select(func.coalesce(func.max(store.scene_roadmap.c.revision), 0)).where(
                        store.scene_roadmap.c.environment_id == str(context.environment_id),
                        store.scene_roadmap.c.organization_id == str(context.organization_id),
                        store.scene_roadmap.c.scene_id == str(scene_id),
                    )
                ).scalar_one()
                + 1
            )
            receiver_name = self._name_for(
                body.receiver_id,
                fallback=actor_name if body.receiver_id == context.executor_id else None,
            )
            roadmap_id = store.new_id()
            connection.execute(
                store.scene_roadmap.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    roadmap_id=str(roadmap_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    scene_id=str(scene_id),
                    revision=revision,
                    near_term_goal=body.near_term_goal,
                    long_term_goal=body.long_term_goal,
                    priority=body.priority,
                    dependencies=body.dependencies,
                    resources=body.resources,
                    acceptance_conditions=body.acceptance_conditions,
                    receiver_id=str(body.receiver_id),
                    receiver_name=receiver_name,
                    decision_version=body.decision_version,
                    evidence_refs=body.evidence_refs,
                    reason=body.reason,
                )
            )
            connection.execute(
                store.planning_scene.update()
                .where(
                    store.planning_scene.c.environment_id == str(context.environment_id),
                    store.planning_scene.c.organization_id == str(context.organization_id),
                    store.planning_scene.c.scene_id == str(scene_id),
                )
                .values(version=int(scene["version"]) + 1, updated_at=now)
            )
            row = (
                connection.execute(
                    select(store.scene_roadmap).where(
                        store.scene_roadmap.c.roadmap_id == str(roadmap_id)
                    )
                )
                .mappings()
                .one()
            )
            view = self._roadmap_view(row)
            self._audit(
                connection,
                context,
                resource_id=roadmap_id,
                event_type="createRoadmap",
                object_ref=f"urn:senly:opportunities:roadmap:{roadmap_id}",
                object_version=revision,
                evidence=body.evidence_refs,
            )
            self._remember(
                connection,
                context,
                operation="createRoadmap",
                key=key,
                digest=digest,
                resource_id=roadmap_id,
                version=revision,
                response=view.model_dump(mode="json"),
            )
            return view

    def _review_view(self, row: RowMapping) -> ReviewView:
        decision = ReviewDecision(row["decision"])
        return ReviewView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            review_id=self._uuid(row["review_id"]),
            scene_id=self._uuid(row["scene_id"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            decision=decision,
            decision_label=REVIEW_LABELS[decision],
            scope=row["scope"],
            readiness_ref=None
            if row["readiness_ref"] is None
            else self._uuid(row["readiness_ref"]),
            readiness_revision=None
            if row["readiness_revision"] is None
            else str(row["readiness_revision"]),
            value_record_ref=None
            if row["value_record_ref"] is None
            else self._uuid(row["value_record_ref"]),
            evidence_refs=list(row["evidence_refs"]),
            reason=row["reason"],
        )

    def list_reviews(
        self, context: TrustedExecutionContext, scene_id: UUID, offset: int, limit: int
    ) -> list[ReviewView]:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            rows = (
                connection.execute(
                    select(store.scene_review)
                    .where(
                        store.scene_review.c.environment_id == str(context.environment_id),
                        store.scene_review.c.organization_id == str(context.organization_id),
                        store.scene_review.c.scene_id == str(scene_id),
                    )
                    .order_by(store.scene_review.c.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            return [self._review_view(row) for row in rows]

    def create_review(
        self,
        context: TrustedExecutionContext,
        scene_id: UUID,
        body: ReviewCreateInput,
        expected: str | None,
        key: str,
    ) -> ReviewView:
        self._require_action(context, "opportunity.manage")
        if body.decision is ReviewDecision.CONTINUE and (
            body.readiness_ref is None or body.readiness_revision is None
        ):
            raise OpportunityFailure(
                422,
                "READINESS_REFERENCE_REQUIRED",
                "继续决定需要引用当前准入记录",
            )
        digest = parameter_digest(
            {
                "scene": str(scene_id),
                "body": body.model_dump(mode="json"),
                "expected": expected,
            }
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "createReview", key, digest)
            if prior is not None:
                return ReviewView.model_validate(prior)
            scene = self._scene_row(connection, context, scene_id, for_update=True)
            if expected is not None and expected != str(scene["version"]):
                raise OpportunityFailure(412, "SCENE_VERSION_CONFLICT", "场景版本已经变化")
            bind_current_readiness = False
            if body.readiness_ref is not None and (
                scene["readiness_ref"] != str(body.readiness_ref)
                or scene["readiness_revision"] != int(body.readiness_revision or 0)
            ):
                bind_current_readiness = (
                    body.decision is ReviewDecision.CONTINUE
                    and body.readiness_revision is not None and self.readiness_match is not None
                    and self.readiness_match(context, scene_id, body.readiness_ref)
                )
                if not bind_current_readiness:
                    raise OpportunityFailure(
                        409, "READINESS_REFERENCE_STALE", "引用的准入记录不是当前场景的生效版本"
                    )
            if body.value_record_ref is not None and scene["value_record_ref"] != str(
                body.value_record_ref
            ):
                raise OpportunityFailure(
                    409,
                    "VALUE_REFERENCE_STALE",
                    "引用的价值记录不是当前版本",
                )
            if body.decision is ReviewDecision.CONTINUE:
                readiness_state, _, missing = self._readiness_for(
                    context,
                    str(body.readiness_ref),
                    body.readiness_revision,
                )
                if readiness_state != "APPROVED":
                    raise OpportunityFailure(
                        409,
                        "READINESS_NOT_APPROVED",
                        "当前准入未通过：" + "；".join(missing),
                    )
            now = datetime.now(UTC)
            if bind_current_readiness:
                connection.execute(store.planning_scene.update().where(
                    store.planning_scene.c.environment_id == str(context.environment_id),
                    store.planning_scene.c.organization_id == str(context.organization_id),
                    store.planning_scene.c.scene_id == str(scene_id),
                ).values(readiness_ref=str(body.readiness_ref),
                         readiness_revision=int(str(body.readiness_revision)),
                         version=int(scene["version"]) + 1, updated_at=now))
            review_id = store.new_id()
            connection.execute(
                store.scene_review.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    review_id=str(review_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    scene_id=str(scene_id),
                    decision=body.decision.value,
                    scope=body.scope,
                    readiness_ref=None
                    if body.readiness_ref is None
                    else str(body.readiness_ref),
                    readiness_revision=None
                    if body.readiness_revision is None
                    else int(body.readiness_revision),
                    value_record_ref=None
                    if body.value_record_ref is None
                    else str(body.value_record_ref),
                    evidence_refs=body.evidence_refs,
                    reason=body.reason,
                )
            )
            row = (
                connection.execute(
                    select(store.scene_review).where(
                        store.scene_review.c.review_id == str(review_id)
                    )
                )
                .mappings()
                .one()
            )
            view = self._review_view(row)
            self._audit(
                connection,
                context,
                resource_id=review_id,
                event_type="createReview",
                object_ref=f"urn:senly:opportunities:review:{review_id}",
                object_version=1,
                evidence=body.evidence_refs,
            )
            self._remember(
                connection,
                context,
                operation="createReview",
                key=key,
                digest=digest,
                resource_id=review_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def _exit_view(self, row: RowMapping) -> ExitView:
        state = ExitState(row["status"])
        return ExitView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            exit_id=self._uuid(row["exit_id"]),
            scene_id=self._uuid(row["scene_id"]),
            version=str(row["version"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            status=state,
            status_label=EXIT_LABELS[state],
            scope=row["scope"],
            open_items=row["open_items"],
            receiver_id=self._uuid(row["receiver_id"]),
            receiver_name=row["receiver_name"],
            effective_at=self._time(row["effective_at"]),
            readiness_ref=None
            if row["readiness_ref"] is None
            else self._uuid(row["readiness_ref"]),
            value_record_ref=None
            if row["value_record_ref"] is None
            else self._uuid(row["value_record_ref"]),
            evidence_refs=list(row["evidence_refs"]),
            reason=row["reason"],
            handoff_refs=list(row["handoff_refs"]),
            stop_result_ref=None
            if row["stop_result_ref"] is None
            else self._uuid(row["stop_result_ref"]),
            open_items_receipt_ref=None
            if row["open_items_receipt_ref"] is None
            else self._uuid(row["open_items_receipt_ref"]),
        )

    def list_exits(
        self, context: TrustedExecutionContext, scene_id: UUID, offset: int, limit: int
    ) -> ExitPage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            statement = select(store.scene_exit).where(
                store.scene_exit.c.environment_id == str(context.environment_id),
                store.scene_exit.c.organization_id == str(context.organization_id),
                store.scene_exit.c.scene_id == str(scene_id),
            )
            total = connection.execute(
                select(func.count()).select_from(statement.subquery())
            ).scalar_one()
            rows = (
                connection.execute(
                    statement.order_by(store.scene_exit.c.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            return ExitPage(
                items=[self._exit_view(row) for row in rows],
                next_cursor=str(offset + limit) if offset + limit < total else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def create_exit(
        self,
        context: TrustedExecutionContext,
        scene_id: UUID,
        body: ExitCreateInput,
        expected: str | None,
        key: str,
        actor_name: str,
    ) -> ExitView:
        self._require_action(context, "opportunity.manage")
        digest = parameter_digest(
            {
                "scene": str(scene_id),
                "body": body.model_dump(mode="json"),
                "expected": expected,
            }
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "createExit", key, digest)
            if prior is not None:
                return ExitView.model_validate(prior)
            scene = self._scene_row(connection, context, scene_id, for_update=True)
            if expected is not None and expected != str(scene["version"]):
                raise OpportunityFailure(412, "SCENE_VERSION_CONFLICT", "场景版本已经变化")
            if scene["readiness_ref"] is not None and (
                body.readiness_ref is None
                or str(body.readiness_ref) != scene["readiness_ref"]
            ):
                raise OpportunityFailure(
                    409,
                    "READINESS_REFERENCE_STALE",
                    "退出申请需要引用当前准入记录",
                )
            if scene["value_record_ref"] is not None and (
                body.value_record_ref is None
                or str(body.value_record_ref) != scene["value_record_ref"]
            ):
                raise OpportunityFailure(
                    409,
                    "VALUE_REFERENCE_STALE",
                    "退出申请需要引用当前价值记录",
                )
            if not body.handoff_refs:
                raise OpportunityFailure(
                    422,
                    "EXIT_HANDOFF_REQUIRED",
                    "退出申请需要登记未结事项交接编号",
                )
            now = datetime.now(UTC)
            exit_id = store.new_id()
            receiver_name = self._name_for(
                body.receiver_id,
                fallback=actor_name if body.receiver_id == context.executor_id else None,
            )
            connection.execute(
                store.scene_exit.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    exit_id=str(exit_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    scene_id=str(scene_id),
                    status=ExitState.PENDING_HANDOFF.value,
                    scope=body.scope,
                    open_items=body.open_items,
                    receiver_id=str(body.receiver_id),
                    receiver_name=receiver_name,
                    effective_at=body.effective_at,
                    readiness_ref=None
                    if body.readiness_ref is None
                    else str(body.readiness_ref),
                    value_record_ref=None
                    if body.value_record_ref is None
                    else str(body.value_record_ref),
                    evidence_refs=body.evidence_refs,
                    reason=body.reason,
                    handoff_refs=body.handoff_refs,
                    stop_result_ref=None,
                    open_items_receipt_ref=None,
                )
            )
            connection.execute(
                store.planning_scene.update()
                .where(
                    store.planning_scene.c.environment_id == str(context.environment_id),
                    store.planning_scene.c.organization_id == str(context.organization_id),
                    store.planning_scene.c.scene_id == str(scene_id),
                )
                .values(version=int(scene["version"]) + 1, updated_at=now)
            )
            row = (
                connection.execute(
                    select(store.scene_exit).where(store.scene_exit.c.exit_id == str(exit_id))
                )
                .mappings()
                .one()
            )
            view = self._exit_view(row)
            self._audit(
                connection,
                context,
                resource_id=exit_id,
                event_type="createExit",
                object_ref=f"urn:senly:opportunities:exit:{exit_id}",
                object_version=1,
                evidence=body.evidence_refs,
            )
            self._remember(
                connection,
                context,
                operation="createExit",
                key=key,
                digest=digest,
                resource_id=exit_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def record_exit_receipt(
        self,
        context: TrustedExecutionContext,
        scene_id: UUID,
        exit_id: UUID,
        body: ExitReceiptInput,
        key: str,
    ) -> ExitView:
        self._require_action(context, "opportunity.manage")
        digest = parameter_digest(
            {
                "scene": str(scene_id),
                "exit": str(exit_id),
                "body": body.model_dump(mode="json"),
            }
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = self._replay(connection, context, "recordExitReceipt", key, digest)
            if prior is not None:
                return ExitView.model_validate(prior)
            current = (
                connection.execute(
                    select(store.scene_exit)
                    .where(
                        store.scene_exit.c.environment_id == str(context.environment_id),
                        store.scene_exit.c.organization_id == str(context.organization_id),
                        store.scene_exit.c.exit_id == str(exit_id),
                        store.scene_exit.c.scene_id == str(scene_id),
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if current is None:
                raise OpportunityFailure(
                    404, "EXIT_UNAVAILABLE", "当前范围没有对应退出申请"
                )
            if ExitState(current["status"]) is ExitState.COMPLETED:
                raise OpportunityFailure(
                    409, "EXIT_ALREADY_COMPLETED", "退出申请已经完成"
                )
            if ExitState(current["status"]) is ExitState.CANCELLED:
                raise OpportunityFailure(
                    409, "EXIT_ALREADY_CANCELLED", "退出申请已经取消"
                )
            if (
                body.stop_result_ref is None
                and body.open_items_receipt_ref is None
            ):
                raise OpportunityFailure(
                    422,
                    "EXIT_RECEIPT_REQUIRED",
                    "请提供停止新任务结果或未结事项接收结果",
                )
            if self.exit_authority is None:
                raise OpportunityFailure(
                    503,
                    "EXIT_RESULT_AUTHORITY_UNAVAILABLE",
                    "FR11 停止结果与 FR30 未结事项接收结果尚未接入，"
                    "不能完成退出",
                )
            stop = (
                str(body.stop_result_ref)
                if body.stop_result_ref is not None
                else current["stop_result_ref"]
            )
            receipt = (
                str(body.open_items_receipt_ref)
                if body.open_items_receipt_ref is not None
                else current["open_items_receipt_ref"]
            )
            if stop is not None and receipt is not None:
                verified = self.exit_authority(
                    context, UUID(stop), UUID(receipt)
                )
                if not (verified.stop_completed and verified.open_items_received):
                    raise OpportunityFailure(
                        409,
                        "EXIT_RECEIPT_NOT_CONFIRMED",
                        "停止新任务或未结事项接收尚未取得原系统完成结果",
                    )
                status = ExitState.COMPLETED
            else:
                status = ExitState.PENDING_HANDOFF
            now = datetime.now(UTC)
            version = int(current["version"]) + 1
            connection.execute(
                store.scene_exit.update()
                .where(
                    store.scene_exit.c.environment_id == str(context.environment_id),
                    store.scene_exit.c.organization_id == str(context.organization_id),
                    store.scene_exit.c.exit_id == str(exit_id),
                )
                .values(
                    status=status.value,
                    stop_result_ref=stop,
                    open_items_receipt_ref=receipt,
                    version=version,
                    updated_at=now,
                )
            )
            if status is ExitState.COMPLETED:
                connection.execute(
                    store.planning_scene.update()
                    .where(
                        store.planning_scene.c.environment_id == str(context.environment_id),
                        store.planning_scene.c.organization_id == str(context.organization_id),
                        store.planning_scene.c.scene_id == str(scene_id),
                    )
                    .values(status="Exited", updated_at=now)
                )
            row = (
                connection.execute(
                    select(store.scene_exit).where(store.scene_exit.c.exit_id == str(exit_id))
                )
                .mappings()
                .one()
            )
            view = self._exit_view(row)
            self._audit(
                connection,
                context,
                resource_id=exit_id,
                event_type="recordExitReceipt",
                object_ref=f"urn:senly:opportunities:exit:{exit_id}",
                object_version=version,
                evidence=[
                    value for value in [stop, receipt] if value is not None
                ],
            )
            self._remember(
                connection,
                context,
                operation="recordExitReceipt",
                key=key,
                digest=digest,
                resource_id=exit_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def scene_history(
        self, context: TrustedExecutionContext, scene_id: UUID
    ) -> HistoryPage:
        with self.engine.connect() as connection:
            self._scope(connection, context)
            self._scene_row(connection, context, scene_id)
            entries: list[HistoryEntry] = []
            for table, kind, title_column, id_column, detail_column in (
                (
                    store.scene_evidence,
                    "evidence",
                    "title",
                    "evidence_id",
                    "note",
                ),
                (store.scene_score, "score", "weighted_score", "score_id", "reason"),
                (
                    store.scene_roadmap,
                    "roadmap",
                    "decision_version",
                    "roadmap_id",
                    "reason",
                ),
                (store.scene_review, "review", "decision", "review_id", "reason"),
                (store.scene_exit, "exit", "status", "exit_id", "reason"),
            ):
                condition = [
                    table.c.environment_id == str(context.environment_id),
                    table.c.organization_id == str(context.organization_id),
                ]
                if "scene_id" in table.c:
                    condition.append(table.c.scene_id == str(scene_id))
                rows = (
                    connection.execute(select(table).where(*condition))
                    .mappings()
                    .all()
                )
                for row in rows:
                    actor_id = self._uuid(row["created_by"])
                    entries.append(
                        HistoryEntry(
                            kind=kind,
                            object_id=self._uuid(row[id_column]),
                            at=self._time(row["created_at"]),
                            actor_id=actor_id,
                            actor_name=self._name_for(
                                actor_id, fallback=str(actor_id)
                            ),
                            title=str(row[title_column]),
                            detail=str(row[detail_column]),
                        )
                    )
            entries.sort(key=lambda item: item.at, reverse=True)
            return HistoryPage(items=entries, as_of=datetime.now(UTC))


def normalize_uuid(value: str) -> UUID:
    return uuid5(NAMESPACE_URL, value)

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.operations import store
from senly.operations.models import (
    AnalysisIssueInput,
    AnalysisIssuePage,
    AnalysisIssueView,
    ApprovalCancelInput,
    ApprovalCreateInput,
    ApprovalDecisionInput,
    ApprovalDecisionRecord,
    ApprovalStatus,
    ApprovalSubmission,
    ApprovalView,
    ApproverOption,
    ApproverOptionView,
    InventoryExceptionPage,
    InventoryExceptionView,
    InventoryFact,
    InventoryStatus,
    InventorySummaryView,
    InventorySyncView,
    IssueStatus,
    MetricAggregate,
    MetricDetailView,
    MetricExplainInput,
    MetricExplainView,
    MetricPointView,
    MetricQuality,
    MetricQueryInput,
    MetricRankingView,
    MetricReportView,
    MetricRequest,
    MetricSnapshot,
    MetricStoreOptionView,
    MetricValueView,
    RecommendationCreateInput,
    RecommendationPatchInput,
    RecommendationStatus,
    RecommendationView,
    TimelinessState,
    TimelinessView,
)

from senly.semantics.models import MetricView as PublishedMetricView

PrincipalName = Callable[[UUID], str | None]
RecommendationAdvisor = Callable[
    [TrustedExecutionContext, InventoryFact, Decimal, str | None], tuple[Decimal, str]
]
OnApprovalCreated = Callable[
    [TrustedExecutionContext, ApprovalView, InventoryFact], tuple[UUID, UUID] | None
]
ApprovalRuntimeLink = Callable[[UUID, UUID, UUID], tuple[UUID, UUID] | None]
MetricExplainer = Callable[[TrustedExecutionContext, dict[str, Any]], dict[str, Any]]
MetricDefinitions = Callable[
    [TrustedExecutionContext, MetricSnapshot, tuple[str, ...]], dict[str, PublishedMetricView]
]
OnIssueCreated = Callable[[TrustedExecutionContext, AnalysisIssueView], None]

ISSUE_LABELS = {
    IssueStatus.PENDING_VERIFICATION: "待验证",
    IssueStatus.IN_PROGRESS: "处理中",
    IssueStatus.COMPLETED: "已完成",
    IssueStatus.CANCELLED: "已取消",
}

INVENTORY_LABELS = {
    InventoryStatus.PENDING: "待处理",
    InventoryStatus.PENDING_APPROVAL: "待审批",
    InventoryStatus.APPROVED: "已批准",
    InventoryStatus.DEFERRED: "已暂缓",
    InventoryStatus.RETURNED: "已退回",
    InventoryStatus.UNKNOWN: "结果未知",
    InventoryStatus.PARTIALLY_FULFILLED: "部分履约",
    InventoryStatus.SOURCE_ACCEPTED: "原系统已接收",
    InventoryStatus.COMPLETED: "业务已完成",
}

NEXT_STEPS = {
    InventoryStatus.PENDING: "计算处置建议",
    InventoryStatus.PENDING_APPROVAL: "查看审批",
    InventoryStatus.APPROVED: "核验执行条件",
    InventoryStatus.DEFERRED: "等待复核",
    InventoryStatus.RETURNED: "重新计算处置建议",
    InventoryStatus.UNKNOWN: "查询原请求回执",
    InventoryStatus.PARTIALLY_FULFILLED: "核对未完成范围",
    InventoryStatus.SOURCE_ACCEPTED: "等待履约回执",
    InventoryStatus.COMPLETED: "查看业务记录",
}

RECOMMENDATION_LABELS = {
    RecommendationStatus.PENDING: "待确认",
    RecommendationStatus.CONFIRMED: "已确认",
    RecommendationStatus.SUPERSEDED: "已重新计算",
    RecommendationStatus.CANCELLED: "已取消",
}

APPROVAL_LABELS = {
    ApprovalStatus.PENDING: "待审批",
    ApprovalStatus.APPROVED: "已批准",
    ApprovalStatus.REJECTED: "已拒绝",
    ApprovalStatus.EXPIRED: "已过期",
    ApprovalStatus.CANCELLED: "已取消",
    ApprovalStatus.SUPERSEDED: "已重新计算",
}

TIMELINESS_LABELS = {
    TimelinessState.VALID: "当前审批有效",
    TimelinessState.EXPIRED: "审批已超过有效期",
    TimelinessState.PARAMETERS_CHANGED: "审批参数与当前库存不一致",
    TimelinessState.AWAITING_DECISION: "等待原审批岗位决定",
    TimelinessState.REJECTED: "原审批已拒绝",
    TimelinessState.CANCELLED: "申请已取消",
    TimelinessState.SUPERSEDED: "申请已被新版本替代",
}

QUALITY_LABELS = {
    MetricQuality.VERIFIED: "已核查",
    MetricQuality.STALE: "数据过期",
    MetricQuality.PARTIAL: "覆盖不完整",
}


class OperationsFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class MetricSource(Protocol):
    def __call__(
        self, context: TrustedExecutionContext, request: MetricRequest
    ) -> MetricSnapshot: ...


class InventorySource(Protocol):
    def list(self, context: TrustedExecutionContext) -> list[InventoryFact]: ...

    def read(self, context: TrustedExecutionContext, case_id: UUID) -> InventoryFact: ...


class ApprovalAuthority(Protocol):
    def submit(
        self,
        context: TrustedExecutionContext,
        *,
        fact: InventoryFact,
        quantity: Decimal,
        unit: str,
        approver_id: UUID,
        valid_until: datetime,
        reason: str,
    ) -> ApprovalSubmission: ...

    def decide(
        self,
        context: TrustedExecutionContext,
        *,
        external_ref: str,
        decision: str,
        reason: str,
        authority_ref: str,
    ) -> ApprovalDecisionRecord: ...

    def approvers(
        self, context: TrustedExecutionContext, case_id: UUID
    ) -> list[ApproverOption]: ...


def decimal_text(value: Decimal | int | float | None) -> str:
    if value is None:
        raise ValueError("数量不能为空")
    number = Decimal(str(value))
    if number == number.to_integral_value():
        return str(number.quantize(Decimal(1)))
    return format(number.normalize(), "f")


def _digest(document: dict[str, Any]) -> str:
    return parameter_digest(document)


class Operations:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        metric_source: MetricSource,
        inventory_source: InventorySource,
        approval_authority: ApprovalAuthority,
        principal_name: PrincipalName | None = None,
        recommendation_advisor: RecommendationAdvisor | None = None,
        on_approval_created: OnApprovalCreated | None = None,
        approval_runtime_link: ApprovalRuntimeLink | None = None,
        metric_explainer: MetricExplainer | None = None,
        metric_definitions: MetricDefinitions | None = None,
        on_issue_created: OnIssueCreated | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.metric_source = metric_source
        self.inventory_source = inventory_source
        self.approval_authority = approval_authority
        self.principal_name = principal_name
        self.recommendation_advisor = recommendation_advisor
        self.on_approval_created = on_approval_created
        self.approval_runtime_link = approval_runtime_link
        self.metric_explainer = metric_explainer
        self.metric_definitions = metric_definitions
        self.on_issue_created = on_issue_created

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
            raise OperationsFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise OperationsFailure(403, "OPERATIONS_SCOPE_DENIED", "当前请求超出授权动作")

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
            raise OperationsFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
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

    def _name_for(self, principal_id: UUID, fallback: str | None = None) -> str:
        if self.principal_name is not None:
            name = self.principal_name(principal_id)
            if name is not None and name.strip():
                return name
        if fallback is not None and fallback.strip():
            return fallback
        raise OperationsFailure(422, "PRINCIPAL_NAME_UNAVAILABLE", "当前范围无法确认人员姓名")

    def _quality(self, value: str) -> MetricQuality:
        try:
            return MetricQuality(value)
        except ValueError as error:
            raise OperationsFailure(
                503, "METRIC_SOURCE_INVALID", "指标服务返回的质量状态无效"
            ) from error

    def _metric_values(
        self, aggregate: MetricAggregate, definition: PublishedMetricView | None
    ) -> MetricValueView:
        quality = self._quality(aggregate.quality_state.value)
        return MetricValueView(
            code=aggregate.code,
            label=aggregate.label if definition is None else definition.name,
            unit=aggregate.unit,
            precision=aggregate.precision,
            formula=aggregate.formula if definition is None else definition.formula,
            source=aggregate.source,
            value=decimal_text(aggregate.value),
            numerator=(
                None if aggregate.numerator is None else decimal_text(aggregate.numerator)
            ),
            denominator=(
                None if aggregate.denominator is None else decimal_text(aggregate.denominator)
            ),
            delta=aggregate.delta,
            quality_state=quality.value,
            definition_id=None if definition is None else UUID(definition.metric_id),
            definition_revision=None if definition is None else definition.version,
        )

    def _ranking(self, item: dict[str, Any]) -> MetricRankingView:
        return MetricRankingView(
            store_id=str(item["store_id"]),
            store_name=str(item["store_name"]),
            value=str(item["value"]),
            order_value=str(item["order_value"]),
            delta=None if item["delta"] is None else str(item["delta"]),
            status=str(item["status"]),
        )

    # 经营指标

    def query_metrics(
        self, context: TrustedExecutionContext, body: MetricQueryInput
    ) -> MetricReportView:
        self._require_action(context, "metric.read")
        request = MetricRequest(
            scope_label=body.scope_label,
            store_ids=tuple(str(item) for item in body.store_ids),
            from_date=body.from_date,
            to_date=body.to_date,
        )
        snapshot = self.metric_source(context, request)
        quality = self._quality(snapshot.quality_state.value)
        missing = snapshot.missing_reason
        if quality is not MetricQuality.VERIFIED and (missing is None or not missing.strip()):
            raise OperationsFailure(503, "METRIC_SOURCE_INVALID", "指标服务缺少数据缺口说明")
        codes = {item.code for item in snapshot.metrics}
        missing_codes = [code for code in body.metric_codes if code not in codes]
        if missing_codes:
            raise OperationsFailure(422, "METRIC_UNAVAILABLE", "当前范围没有对应指标结果")
        aggregates = [item for item in snapshot.metrics if item.code in set(body.metric_codes)]
        definitions = (
            self.metric_definitions(context, snapshot, tuple(body.metric_codes))
            if self.metric_definitions is not None else {}
        )
        metric_views = [self._metric_values(item, definitions.get(item.code)) for item in aggregates]
        query_id = store.new_id()
        now = datetime.now(UTC)
        conclusion_allowed = quality is MetricQuality.VERIFIED and not missing
        metrics_json: list[dict[str, Any]] = []
        for view in metric_views:
            entry = view.model_dump(mode="json")
            if view.code in definitions:
                entry["definition_dimensions"] = definitions[view.code].dimensions.split("、")
            metrics_json.append(entry)
        ranking_json = [
            {
                "store_id": item.store_id,
                "store_name": item.store_name,
                "value": decimal_text(item.value),
                "order_value": decimal_text(item.order_value),
                "delta": item.delta,
                "status": item.status,
            }
            for item in snapshot.ranking
        ]
        trend_json = [
            {"label": item.label, "value": decimal_text(item.value)} for item in snapshot.trend
        ]
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            for aggregate in aggregates:
                exists = connection.execute(
                    select(store.metric_definition.c.definition_id).where(
                        store.metric_definition.c.environment_id == scope["environment"],
                        store.metric_definition.c.organization_id == scope["organization"],
                        store.metric_definition.c.metric_code == aggregate.code,
                        store.metric_definition.c.metric_version == snapshot.metric_version,
                    )
                ).first()
                values = {
                    "name": aggregate.label,
                    "unit": aggregate.unit,
                    "formula": aggregate.formula,
                    "dimensions": ["组织", "门店", "日期"],
                    "metric_version": snapshot.metric_version,
                    "source": aggregate.source,
                    "precision": aggregate.precision,
                    "quality_state": quality.value,
                    "mapping_version": snapshot.mapping_version,
                    "missing_reason": missing,
                    "updated_at": now,
                }
                if exists is None:
                    connection.execute(
                        store.metric_definition.insert().values(
                            environment_id=scope["environment"],
                            organization_id=scope["organization"],
                            definition_id=str(store.new_id()),
                            version=1,
                            created_at=now,
                            created_by=str(context.initiator_id),
                            metric_code=aggregate.code,
                            **values,
                        )
                    )
                else:
                    connection.execute(
                        update(store.metric_definition)
                        .where(
                            store.metric_definition.c.environment_id == scope["environment"],
                            store.metric_definition.c.organization_id == scope["organization"],
                            store.metric_definition.c.metric_code == aggregate.code,
                            store.metric_definition.c.metric_version
                            == snapshot.metric_version,
                        )
                        .values(**values)
                    )
            connection.execute(
                store.metric_query.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    query_id=str(query_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.initiator_id),
                    updated_at=now,
                    scope_label=body.scope_label,
                    store_ids=[str(item) for item in body.store_ids],
                    period_from=body.from_date,
                    period_to=body.to_date,
                    data_as_of=snapshot.data_as_of,
                    source_version=snapshot.source_version,
                    metric_version=snapshot.metric_version,
                    mapping_version=snapshot.mapping_version,
                    quality_state=quality.value,
                    missing_reason=missing,
                    conclusion_allowed=conclusion_allowed,
                    metrics=metrics_json,
                    ranking=ranking_json,
                    trend=trend_json,
                )
            )
        return MetricReportView(
            query_id=query_id,
            scope_label=body.scope_label,
            store_ids=[str(item) for item in body.store_ids],
            from_date=body.from_date,
            to_date=body.to_date,
            data_as_of=snapshot.data_as_of,
            source_version=snapshot.source_version,
            metric_version=snapshot.metric_version,
            mapping_version=snapshot.mapping_version,
            quality_state=quality.value,
            quality_label=QUALITY_LABELS[quality],
            missing_reason=missing,
            conclusion_allowed=conclusion_allowed,
            stores=[
                MetricStoreOptionView(
                    store_id=item.store_id, store_name=item.store_name
                )
                for item in snapshot.stores
            ],
            metrics=metric_views,
            ranking=[self._ranking(item) for item in ranking_json],
            trend=[
                MetricPointView(label=item.label, value=decimal_text(item.value))
                for item in snapshot.trend
            ],
            can_create_issue=conclusion_allowed,
        )

    def metric_detail(
        self,
        context: TrustedExecutionContext,
        metric_code: str,
        query_id: UUID | None,
    ) -> MetricDetailView:
        self._require_action(context, "metric.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.metric_query).where(
                store.metric_query.c.environment_id == scope["environment"],
                store.metric_query.c.organization_id == scope["organization"],
            )
            if query_id is not None:
                statement = statement.where(store.metric_query.c.query_id == str(query_id))
            row = (
                connection.execute(
                    statement.order_by(store.metric_query.c.created_at.desc()).limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise OperationsFailure(404, "METRIC_QUERY_UNAVAILABLE", "当前范围没有指标查询记录")
            metrics = [item for item in row["metrics"] if item.get("code") == metric_code]
            if not metrics:
                raise OperationsFailure(404, "METRIC_UNAVAILABLE", "当前查询没有对应指标")
            aggregate = metrics[0]
            definition = (
                connection.execute(
                    select(store.metric_definition).where(
                        store.metric_definition.c.environment_id == scope["environment"],
                        store.metric_definition.c.organization_id == scope["organization"],
                        store.metric_definition.c.metric_code == metric_code,
                        store.metric_definition.c.metric_version == row["metric_version"],
                    )
                )
                .mappings()
                .one_or_none()
            )
        quality = self._quality(str(row["quality_state"]))
        return MetricDetailView(
            query_id=self._uuid(row["query_id"]),
            metric_code=metric_code,
            name=str(aggregate["label"]),
            unit=str(aggregate["unit"]),
            precision=int(aggregate["precision"]),
            formula=str(aggregate["formula"]),
            dimensions=(
                aggregate.get("definition_dimensions")
                or ([str(item) for item in definition["dimensions"]]
                    if definition is not None else ["组织", "门店", "日期"])
            ),
            metric_version=str(row["metric_version"]),
            mapping_version=str(row["mapping_version"]),
            source=str(aggregate["source"]),
            data_as_of=self._time(row["data_as_of"]),
            quality_state=quality.value,
            quality_label=QUALITY_LABELS[quality],
            missing_reason=None if row["missing_reason"] is None else str(row["missing_reason"]),
            conclusion_allowed=bool(row["conclusion_allowed"]),
            values=[self._ranking(item) for item in row["ranking"]],
            trend=[
                MetricPointView(label=str(item["label"]), value=str(item["value"]))
                for item in row["trend"]
            ],
            definition_id=aggregate.get("definition_id"),
            definition_revision=aggregate.get("definition_revision"),
        )

    def create_issue(
        self,
        context: TrustedExecutionContext,
        body: AnalysisIssueInput,
        key: str,
        actor_name: str,
    ) -> AnalysisIssueView:
        self._require_action(context, "analysis.issue.create")
        digest = _digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            replay = self._replay(connection, context, "createAnalysisIssue", key, digest)
            if replay is not None:
                return AnalysisIssueView.model_validate(replay)
            scope = self._scope(connection, context)
            query = (
                connection.execute(
                    select(store.metric_query).where(
                        store.metric_query.c.environment_id == scope["environment"],
                        store.metric_query.c.organization_id == scope["organization"],
                        store.metric_query.c.query_id == str(body.query_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if query is None:
                raise OperationsFailure(404, "METRIC_QUERY_UNAVAILABLE", "当前范围没有指标查询记录")
            if not query["conclusion_allowed"]:
                raise OperationsFailure(
                    409,
                    "METRIC_CONCLUSION_BLOCKED",
                    "当前数据水位或质量不允许建立基于当前结论的事项",
                )
            matches = [
                item
                for item in query["metrics"]
                if item.get("code") == body.metric_code
                and query["metric_version"] == body.metric_version
            ]
            if not matches:
                raise OperationsFailure(
                    422, "METRIC_VERSION_MISMATCH", "关联指标版本与当前查询不一致"
                )
            if body.due_date < datetime.now(UTC).date():
                raise OperationsFailure(422, "ISSUE_DUE_DATE_INVALID", "处理期限不能早于当前日期")
            owner_name = (
                actor_name if body.owner_id == context.initiator_id else body.owner_name
            )
            now = datetime.now(UTC)
            issue_id = store.new_id()
            issue_number = f"ISSUE-{now:%Y%m%d}-{issue_id.hex[:6].upper()}"
            connection.execute(
                store.analysis_issue.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    issue_id=str(issue_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.initiator_id),
                    updated_at=now,
                    issue_number=issue_number,
                    query_id=str(body.query_id),
                    name=body.name,
                    evidence_ref=body.evidence_ref,
                    hypothesis=body.hypothesis,
                    owner_id=str(body.owner_id),
                    owner_name=owner_name,
                    due_date=body.due_date,
                    metric_code=body.metric_code,
                    metric_version=body.metric_version,
                    priority=body.priority,
                    scope=body.scope,
                    verification_materials=body.verification_materials,
                    status=IssueStatus.PENDING_VERIFICATION.value,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=issue_id,
                event_type="createAnalysisIssue",
                object_ref=f"analysis_issue/{issue_id}",
                object_version=1,
                evidence=[body.evidence_ref, str(body.query_id)],
            )
            view = self._issue_view(
                self._issue_row(connection, scope, issue_id, for_update=False)
            )
            self._remember(
                connection,
                context,
                operation="createAnalysisIssue",
                key=key,
                digest=digest,
                resource_id=issue_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
        if self.on_issue_created is not None:
            self.on_issue_created(context, view)
        return view

    def list_issues(
        self,
        context: TrustedExecutionContext,
        *,
        status: IssueStatus | None = None,
        metric_code: str | None = None,
        query: str | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> AnalysisIssuePage:
        self._require_action(context, "analysis.issue.read")
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.analysis_issue).where(
                store.analysis_issue.c.environment_id == scope["environment"],
                store.analysis_issue.c.organization_id == scope["organization"],
            )
            if status is not None:
                statement = statement.where(store.analysis_issue.c.status == status.value)
            if metric_code is not None:
                statement = statement.where(store.analysis_issue.c.metric_code == metric_code)
            if query:
                pattern = f"%{query}%"
                statement = statement.where(
                    store.analysis_issue.c.name.ilike(pattern)
                    | store.analysis_issue.c.issue_number.ilike(pattern)
                    | store.analysis_issue.c.hypothesis.ilike(pattern)
                )
            total = len(connection.execute(statement).all())
            rows = (
                connection.execute(
                    statement.order_by(store.analysis_issue.c.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            items = [self._issue_view(row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return AnalysisIssuePage(
                items=items, next_cursor=next_cursor, total=total, as_of=datetime.now(UTC)
            )

    def explain_metric(
        self, context: TrustedExecutionContext, body: MetricExplainInput
    ) -> MetricExplainView:
        self._require_action(context, "metric.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.metric_query).where(
                        store.metric_query.c.environment_id == scope["environment"],
                        store.metric_query.c.organization_id == scope["organization"],
                        store.metric_query.c.query_id == str(body.query_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise OperationsFailure(404, "METRIC_QUERY_UNAVAILABLE", "当前范围没有指标查询记录")
            if not row["conclusion_allowed"]:
                raise OperationsFailure(
                    409,
                    "METRIC_CONCLUSION_BLOCKED",
                    "当前数据水位或质量不允许生成指标分析结论",
                )
            matches = [item for item in row["metrics"] if item.get("code") == body.metric_code]
            if not matches:
                raise OperationsFailure(404, "METRIC_UNAVAILABLE", "当前查询没有对应指标")
            aggregate = matches[0]
        if self.metric_explainer is None:
            raise OperationsFailure(
                503, "METRIC_EXPLAINER_UNAVAILABLE", "当前未接通经营指标大模型解释能力"
            )
        report_context = {
            "query_id": str(row["query_id"]),
            "metric_code": body.metric_code,
            "metric_name": str(aggregate["label"]),
            "metric_version": str(row["metric_version"]),
            "mapping_version": str(row["mapping_version"]),
            "scope_label": str(row["scope_label"]),
            "period_from": str(row["period_from"]),
            "period_to": str(row["period_to"]),
            "data_as_of": self._time(row["data_as_of"]).isoformat(),
            "value": str(aggregate["value"]),
            "unit": str(aggregate["unit"]),
            "formula": str(aggregate["formula"]),
            "delta": aggregate.get("delta"),
            "ranking": row["ranking"],
            "trend": row["trend"],
        }
        explained = self.metric_explainer(context, report_context)
        with self.engine.begin() as connection:
            self._scope(connection, context)
            self._audit(
                connection,
                context,
                resource_id=self._uuid(row["query_id"]),
                event_type="explainMetricReport",
                object_ref=f"metric_query/{row['query_id']}:{body.metric_code}",
                object_version=int(row["version"]),
                evidence=[
                    str(row["query_id"]),
                    str(explained.get("model_call_id") or body.metric_code),
                ],
            )
        return MetricExplainView(
            query_id=self._uuid(row["query_id"]),
            metric_code=body.metric_code,
            metric_name=str(aggregate["label"]),
            metric_version=str(row["metric_version"]),
            data_as_of=self._time(row["data_as_of"]),
            summary=str(explained["summary"]),
            drivers=[str(item) for item in explained.get("drivers", [])],
            recommended_actions=[str(item) for item in explained.get("recommended_actions", [])],
            model_version=str(explained.get("model_version") or "model"),
            model_call_id=(
                None
                if explained.get("model_call_id") is None
                else str(explained["model_call_id"])
            ),
            provider_request_id=(
                None
                if explained.get("provider_request_id") is None
                else str(explained["provider_request_id"])
            ),
        )

    def get_issue(self, context: TrustedExecutionContext, issue_id: UUID) -> AnalysisIssueView:
        self._require_action(context, "analysis.issue.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._issue_view(
                self._issue_row(connection, scope, issue_id, for_update=False)
            )

    def _issue_row(
        self,
        connection: Connection,
        scope: dict[str, str],
        issue_id: UUID,
        *,
        for_update: bool,
    ) -> RowMapping:
        statement = select(store.analysis_issue).where(
            store.analysis_issue.c.environment_id == scope["environment"],
            store.analysis_issue.c.organization_id == scope["organization"],
            store.analysis_issue.c.issue_id == str(issue_id),
        )
        if for_update:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise OperationsFailure(404, "ANALYSIS_ISSUE_UNAVAILABLE", "当前范围没有对应事项")
        return row

    def _issue_view(self, row: RowMapping) -> AnalysisIssueView:
        status = IssueStatus(str(row["status"]))
        return AnalysisIssueView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            issue_id=self._uuid(row["issue_id"]),
            issue_number=str(row["issue_number"]),
            version=str(row["version"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            updated_at=self._time(row["updated_at"]),
            query_id=self._uuid(row["query_id"]),
            name=str(row["name"]),
            evidence_ref=str(row["evidence_ref"]),
            hypothesis=str(row["hypothesis"]),
            owner_id=self._uuid(row["owner_id"]),
            owner_name=str(row["owner_name"]),
            due_date=row["due_date"],
            metric_code=str(row["metric_code"]),
            metric_version=str(row["metric_version"]),
            priority=str(row["priority"]),
            scope=str(row["scope"]),
            verification_materials=[str(item) for item in row["verification_materials"]],
            status=status.value,
            status_label=ISSUE_LABELS[status],
            can_assign=status is IssueStatus.PENDING_VERIFICATION,
        )

    # 库存异常与建议

    def sync_inventory(self, context: TrustedExecutionContext) -> InventorySyncView:
        self._require_action(context, "inventory.sync")
        facts = self.inventory_source.list(context)
        if not facts:
            raise OperationsFailure(503, "INVENTORY_SOURCE_EMPTY", "库存服务没有返回可登记事实")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            source_versions: set[str] = set()
            for fact in facts:
                source_versions.add(fact.source_version)
                existing = (
                    connection.execute(
                        select(store.inventory_exception).where(
                            store.inventory_exception.c.environment_id == scope["environment"],
                            store.inventory_exception.c.organization_id == scope["organization"],
                            store.inventory_exception.c.case_id == str(fact.case_id),
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                values = {
                    "case_number": fact.case_number,
                    "sku": fact.sku,
                    "product_name": fact.product_name,
                    "store_id": fact.store_id,
                    "store_name": fact.store_name,
                    "exception_type": fact.exception_type,
                    "current_stock": fact.current_stock,
                    "safety_stock": fact.safety_stock,
                    "unit": fact.unit,
                    "batch": fact.batch,
                    "daily_sales": fact.daily_sales,
                    "unit_price": fact.unit_price,
                    "data_as_of": fact.data_as_of,
                    "source": fact.source,
                    "source_version": fact.source_version,
                    "rule_version": fact.rule_version,
                    "owner_id": str(fact.owner_id),
                    "owner_name": fact.owner_name,
                    "synced_at": now,
                    "updated_at": now,
                }
                if existing is None:
                    connection.execute(
                        store.inventory_exception.insert().values(
                            environment_id=scope["environment"],
                            organization_id=scope["organization"],
                            case_id=str(fact.case_id),
                            version=1,
                            created_at=now,
                            created_by=str(context.initiator_id),
                            status=InventoryStatus.PENDING.value,
                            **values,
                        )
                    )
                else:
                    changed = existing["source_version"] != fact.source_version
                    connection.execute(
                        update(store.inventory_exception)
                        .where(
                            store.inventory_exception.c.environment_id == scope["environment"],
                            store.inventory_exception.c.organization_id
                            == scope["organization"],
                            store.inventory_exception.c.case_id == str(fact.case_id),
                        )
                        .values(version=int(existing["version"]) + 1, **values)
                    )
                    if changed:
                        self._supersede_for_change(
                            connection, scope, fact.case_id, now
                        )
                        connection.execute(
                            update(store.inventory_exception)
                            .where(
                                store.inventory_exception.c.environment_id
                                == scope["environment"],
                                store.inventory_exception.c.organization_id
                                == scope["organization"],
                                store.inventory_exception.c.case_id == str(fact.case_id),
                                store.inventory_exception.c.status
                                == InventoryStatus.PENDING_APPROVAL.value,
                            )
                            .values(status=InventoryStatus.PENDING.value)
                        )
            if len(source_versions) != 1:
                raise OperationsFailure(
                    503, "INVENTORY_SOURCE_VERSION_INVALID", "库存服务返回了不一致的源版本"
                )
        return InventorySyncView(
            synced=len(facts),
            as_of=now,
            source_version=next(iter(source_versions)),
        )

    def _supersede_for_change(
        self,
        connection: Connection,
        scope: dict[str, str],
        case_id: UUID,
        now: datetime,
    ) -> None:
        connection.execute(
            update(store.inventory_recommendation)
            .where(
                store.inventory_recommendation.c.environment_id == scope["environment"],
                store.inventory_recommendation.c.organization_id == scope["organization"],
                store.inventory_recommendation.c.case_id == str(case_id),
                store.inventory_recommendation.c.status.in_(
                    [RecommendationStatus.PENDING.value, RecommendationStatus.CONFIRMED.value]
                ),
            )
            .values(status=RecommendationStatus.SUPERSEDED.value, updated_at=now)
        )
        connection.execute(
            update(store.approval_application)
            .where(
                store.approval_application.c.environment_id == scope["environment"],
                store.approval_application.c.organization_id == scope["organization"],
                store.approval_application.c.case_id == str(case_id),
                store.approval_application.c.status == ApprovalStatus.PENDING.value,
            )
            .values(status=ApprovalStatus.SUPERSEDED.value, updated_at=now)
        )

    def list_exceptions(
        self,
        context: TrustedExecutionContext,
        *,
        status: InventoryStatus | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> InventoryExceptionPage:
        self._require_action(context, "inventory.read")
        statuses = None if status is None else [status.value]
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            filters = [
                store.inventory_exception.c.environment_id == scope["environment"],
                store.inventory_exception.c.organization_id == scope["organization"],
            ]
            if statuses is not None:
                filters.append(store.inventory_exception.c.status.in_(statuses))
            if query:
                needle = f"%{query.strip()}%"
                filters.append(
                    store.inventory_exception.c.product_name.ilike(needle)
                    | store.inventory_exception.c.case_number.ilike(needle)
                    | store.inventory_exception.c.store_name.ilike(needle)
                )
            total = int(
                connection.execute(
                    select(func.count()).select_from(store.inventory_exception).where(*filters)
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    select(store.inventory_exception)
                    .where(*filters)
                    .order_by(
                        store.inventory_exception.c.created_at.desc(),
                        store.inventory_exception.c.case_id,
                    )
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            recommendations = self._latest_recommendations(
                connection, scope, [str(row["case_id"]) for row in rows]
            )
            as_of = datetime.now(UTC)
            items = [
                self._exception_view(row, recommendations.get(str(row["case_id"])))
                for row in rows
            ]
        next_cursor = str(offset + len(rows)) if offset + len(rows) < total else None
        return InventoryExceptionPage(
            items=items, next_cursor=next_cursor, total=total, as_of=as_of
        )

    def exception_summary(self, context: TrustedExecutionContext) -> InventorySummaryView:
        self._require_action(context, "inventory.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            rows = (
                connection.execute(
                    select(
                        store.inventory_exception.c.status,
                        store.inventory_exception.c.exception_type,
                        func.count().label("total"),
                    )
                    .where(
                        store.inventory_exception.c.environment_id == scope["environment"],
                        store.inventory_exception.c.organization_id == scope["organization"],
                    )
                    .group_by(
                        store.inventory_exception.c.status,
                        store.inventory_exception.c.exception_type,
                    )
                )
                .mappings()
                .all()
            )
            pending_recommendations = int(
                connection.execute(
                    select(func.count(func.distinct(store.inventory_recommendation.c.case_id)))
                    .where(
                        store.inventory_recommendation.c.environment_id
                        == scope["environment"],
                        store.inventory_recommendation.c.organization_id
                        == scope["organization"],
                        store.inventory_recommendation.c.status.in_(
                            [
                                RecommendationStatus.PENDING.value,
                                RecommendationStatus.CONFIRMED.value,
                            ]
                        ),
                    )
                ).scalar_one()
            )
        counts: dict[str, int] = {}
        total = 0
        low_stock = 0
        in_fulfillment = 0
        for row in rows:
            count = int(row["total"])
            status = InventoryStatus(str(row["status"]))
            counts[INVENTORY_LABELS[status]] = counts.get(INVENTORY_LABELS[status], 0) + count
            total += count
            if row["exception_type"] == "库存不足":
                low_stock += count
            if status in {
                InventoryStatus.PARTIALLY_FULFILLED,
                InventoryStatus.SOURCE_ACCEPTED,
            }:
                in_fulfillment += count
        return InventorySummaryView(
            counts=counts,
            total=total,
            low_stock=low_stock,
            pending_recommendations=pending_recommendations,
            in_fulfillment=in_fulfillment,
            as_of=datetime.now(UTC),
        )

    def _latest_recommendations(
        self,
        connection: Connection,
        scope: dict[str, str],
        case_ids: Sequence[str],
    ) -> dict[str, RowMapping]:
        if not case_ids:
            return {}
        rows = (
            connection.execute(
                select(store.inventory_recommendation)
                .where(
                    store.inventory_recommendation.c.environment_id == scope["environment"],
                    store.inventory_recommendation.c.organization_id == scope["organization"],
                    store.inventory_recommendation.c.case_id.in_(list(case_ids)),
                )
                .order_by(
                    store.inventory_recommendation.c.case_id,
                    store.inventory_recommendation.c.revision.desc(),
                )
            )
            .mappings()
            .all()
        )
        result: dict[str, RowMapping] = {}
        for row in rows:
            result.setdefault(str(row["case_id"]), row)
        return result

    def _exception_view(
        self, row: RowMapping, recommendation: RowMapping | None
    ) -> InventoryExceptionView:
        status = InventoryStatus(str(row["status"]))
        return InventoryExceptionView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            case_id=self._uuid(row["case_id"]),
            case_number=str(row["case_number"]),
            version=str(row["version"]),
            sku=str(row["sku"]),
            product_name=str(row["product_name"]),
            store_id=str(row["store_id"]),
            store_name=str(row["store_name"]),
            exception_type=str(row["exception_type"]),
            current_stock=decimal_text(row["current_stock"]),
            safety_stock=decimal_text(row["safety_stock"]),
            unit=str(row["unit"]),
            batch=str(row["batch"]),
            daily_sales=decimal_text(row["daily_sales"]),
            unit_price=decimal_text(row["unit_price"]),
            data_as_of=self._time(row["data_as_of"]),
            source=str(row["source"]),
            source_version=str(row["source_version"]),
            rule_version=str(row["rule_version"]),
            status=status.value,
            status_label=INVENTORY_LABELS[status],
            owner_id=self._uuid(row["owner_id"]),
            owner_name=str(row["owner_name"]),
            next_step=NEXT_STEPS[status],
            latest_recommendation_id=(
                None if recommendation is None else self._uuid(recommendation["recommendation_id"])
            ),
            can_recommend=status
            in {
                InventoryStatus.PENDING,
                InventoryStatus.RETURNED,
                InventoryStatus.DEFERRED,
            },
        )

    def get_exception(
        self, context: TrustedExecutionContext, case_id: UUID
    ) -> InventoryExceptionView:
        self._require_action(context, "inventory.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = self._exception_row(connection, scope, case_id, for_update=False)
            recommendation = self._latest_recommendations(
                connection, scope, [str(case_id)]
            ).get(str(case_id))
            return self._exception_view(row, recommendation)

    def _exception_row(
        self,
        connection: Connection,
        scope: dict[str, str],
        case_id: UUID,
        *,
        for_update: bool,
    ) -> RowMapping:
        statement = select(store.inventory_exception).where(
            store.inventory_exception.c.environment_id == scope["environment"],
            store.inventory_exception.c.organization_id == scope["organization"],
            store.inventory_exception.c.case_id == str(case_id),
        )
        if for_update:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise OperationsFailure(404, "INVENTORY_CASE_UNAVAILABLE", "当前范围没有对应库存异常")
        return row

    def create_recommendation(
        self,
        context: TrustedExecutionContext,
        case_id: UUID,
        body: RecommendationCreateInput,
        key: str,
    ) -> RecommendationView:
        self._require_action(context, "inventory.recommendation.write")
        digest = _digest(
            {"case_id": str(case_id), "reason": body.reason, "operation": "recommend"}
        )
        allowed_statuses = {
            InventoryStatus.PENDING,
            InventoryStatus.RETURNED,
            InventoryStatus.DEFERRED,
            InventoryStatus.PENDING_APPROVAL,
        }
        with self.engine.begin() as connection:
            replay = self._replay(
                connection, context, "createInventoryRecommendation", key, digest
            )
            if replay is not None:
                return RecommendationView.model_validate(replay)
            scope = self._scope(connection, context)
            row = self._exception_row(connection, scope, case_id, for_update=False)
            status = InventoryStatus(str(row["status"]))
            if status not in allowed_statuses:
                raise OperationsFailure(
                    409, "INVENTORY_CASE_STATE_BLOCKED", "当前库存异常状态不允许重新计算建议"
                )
            fact = self.inventory_source.read(context, case_id)
            if fact.unit.strip() == "" or fact.batch.strip() == "":
                raise OperationsFailure(
                    409, "INVENTORY_UNIT_UNAVAILABLE", "批次或单位缺失，不能生成可执行建议"
                )
            if fact.current_stock >= fact.safety_stock:
                raise OperationsFailure(
                    409, "INVENTORY_SHORTAGE_RESOLVED", "当前库存已达到安全库存，不需要补货建议"
                )
        base_quantity = (fact.safety_stock - fact.current_stock).quantize(Decimal("0.01"))
        if self.recommendation_advisor is not None:
            quantity, basis = self.recommendation_advisor(
                context, fact, base_quantity, body.reason
            )
            quantity = quantity.quantize(Decimal("0.01"))
        else:
            quantity = base_quantity
            basis = (
                f"按 {fact.rule_version}：安全库存 {decimal_text(fact.safety_stock)}{fact.unit}"
                f" − 当前可用 {decimal_text(fact.current_stock)}{fact.unit}；"
                f"近 7 天日均销售 {decimal_text(fact.daily_sales)}{fact.unit}。"
            )
        with self.engine.begin() as connection:
            replay = self._replay(
                connection, context, "createInventoryRecommendation", key, digest
            )
            if replay is not None:
                return RecommendationView.model_validate(replay)
            scope = self._scope(connection, context)
            row = self._exception_row(connection, scope, case_id, for_update=True)
            status = InventoryStatus(str(row["status"]))
            if status not in allowed_statuses:
                raise OperationsFailure(
                    409, "INVENTORY_CASE_STATE_BLOCKED", "当前库存异常状态不允许重新计算建议"
                )
            current_fact = self.inventory_source.read(context, case_id)
            if current_fact.source_version != fact.source_version:
                raise OperationsFailure(
                    409, "RECOMMENDATION_STALE", "库存源数据已经变化，需要重新计算建议"
                )
            now = datetime.now(UTC)
            revision = int(
                connection.execute(
                    select(func.coalesce(func.max(store.inventory_recommendation.c.revision), 0))
                    .where(
                        store.inventory_recommendation.c.environment_id == scope["environment"],
                        store.inventory_recommendation.c.organization_id
                        == scope["organization"],
                        store.inventory_recommendation.c.case_id == str(case_id),
                    )
                ).scalar_one()
            ) + 1
            connection.execute(
                update(store.inventory_recommendation)
                .where(
                    store.inventory_recommendation.c.environment_id == scope["environment"],
                    store.inventory_recommendation.c.organization_id == scope["organization"],
                    store.inventory_recommendation.c.case_id == str(case_id),
                    store.inventory_recommendation.c.status.in_(
                        [
                            RecommendationStatus.PENDING.value,
                            RecommendationStatus.CONFIRMED.value,
                        ]
                    ),
                )
                .values(status=RecommendationStatus.SUPERSEDED.value, updated_at=now)
            )
            connection.execute(
                update(store.approval_application)
                .where(
                    store.approval_application.c.environment_id == scope["environment"],
                    store.approval_application.c.organization_id == scope["organization"],
                    store.approval_application.c.case_id == str(case_id),
                    store.approval_application.c.status == ApprovalStatus.PENDING.value,
                )
                .values(status=ApprovalStatus.SUPERSEDED.value, updated_at=now)
            )
            recommendation_id = store.new_id()
            connection.execute(
                store.inventory_recommendation.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    recommendation_id=str(recommendation_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.initiator_id),
                    updated_at=now,
                    case_id=str(case_id),
                    revision=revision,
                    quantity=quantity,
                    unit=current_fact.unit,
                    basis=basis,
                    rule_version=current_fact.rule_version,
                    snapshot_version=current_fact.source_version,
                    source_as_of=current_fact.data_as_of,
                    valid_until=now + timedelta(hours=8),
                    status=RecommendationStatus.PENDING.value,
                    modification_reason=body.reason or "按当前库存快照计算",
                    confirmed_by=None,
                    confirmed_name=None,
                    confirmed_at=None,
                )
            )
            connection.execute(
                update(store.inventory_exception)
                .where(
                    store.inventory_exception.c.environment_id == scope["environment"],
                    store.inventory_exception.c.organization_id == scope["organization"],
                    store.inventory_exception.c.case_id == str(case_id),
                )
                .values(
                    version=int(row["version"]) + 1,
                    current_stock=current_fact.current_stock,
                    safety_stock=current_fact.safety_stock,
                    daily_sales=current_fact.daily_sales,
                    unit_price=current_fact.unit_price,
                    data_as_of=current_fact.data_as_of,
                    source_version=current_fact.source_version,
                    rule_version=current_fact.rule_version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=recommendation_id,
                event_type="createInventoryRecommendation",
                object_ref=f"inventory_recommendation/{recommendation_id}",
                object_version=1,
                evidence=[current_fact.source_version, current_fact.rule_version],
            )
            view = self._recommendation_view(
                self._recommendation_row(connection, scope, recommendation_id), current_fact
            )
            self._remember(
                connection,
                context,
                operation="createInventoryRecommendation",
                key=key,
                digest=digest,
                resource_id=recommendation_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def _recommendation_row(
        self, connection: Connection, scope: dict[str, str], recommendation_id: UUID
    ) -> RowMapping:
        row = (
            connection.execute(
                select(store.inventory_recommendation).where(
                    store.inventory_recommendation.c.environment_id == scope["environment"],
                    store.inventory_recommendation.c.organization_id == scope["organization"],
                    store.inventory_recommendation.c.recommendation_id
                    == str(recommendation_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise OperationsFailure(404, "RECOMMENDATION_UNAVAILABLE", "当前范围没有对应处置建议")
        return row

    def _recommendation_view(
        self, row: RowMapping, fact: InventoryFact
    ) -> RecommendationView:
        status = RecommendationStatus(str(row["status"]))
        return RecommendationView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            recommendation_id=self._uuid(row["recommendation_id"]),
            case_id=self._uuid(row["case_id"]),
            version=str(row["version"]),
            revision=str(row["revision"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            updated_at=self._time(row["updated_at"]),
            quantity=decimal_text(row["quantity"]),
            unit=str(row["unit"]),
            basis=str(row["basis"]),
            rule_version=str(row["rule_version"]),
            snapshot_version=str(row["snapshot_version"]),
            source_as_of=self._time(row["source_as_of"]),
            valid_until=self._time(row["valid_until"]),
            status=status.value,
            status_label=RECOMMENDATION_LABELS[status],
            modification_reason=str(row["modification_reason"]),
            confirmed_by=(
                None if row["confirmed_by"] is None else self._uuid(row["confirmed_by"])
            ),
            confirmed_name=(
                None if row["confirmed_name"] is None else str(row["confirmed_name"])
            ),
            confirmed_at=(
                None if row["confirmed_at"] is None else self._time(row["confirmed_at"])
            ),
            current_stock=decimal_text(fact.current_stock),
            safety_stock=decimal_text(fact.safety_stock),
            can_confirm=status is RecommendationStatus.PENDING,
            can_apply=status is RecommendationStatus.CONFIRMED,
        )

    def get_recommendation(
        self, context: TrustedExecutionContext, recommendation_id: UUID
    ) -> RecommendationView:
        self._require_action(context, "inventory.recommendation.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = self._recommendation_row(connection, scope, recommendation_id)
            fact = self.inventory_source.read(context, self._uuid(row["case_id"]))
            return self._recommendation_view(row, fact)

    def patch_recommendation(
        self,
        context: TrustedExecutionContext,
        recommendation_id: UUID,
        body: RecommendationPatchInput,
        expected_version: str | None,
        key: str,
        actor_name: str,
    ) -> RecommendationView:
        self._require_action(context, "inventory.recommendation.write")
        if expected_version is None:
            raise OperationsFailure(428, "VERSION_REQUIRED", "当前动作需要指定资源版本")
        digest = _digest(
            {
                "recommendation_id": str(recommendation_id),
                "quantity": str(body.quantity),
                "reason": body.reason,
                "intent": body.intent,
                "expected_version": expected_version,
            }
        )
        with self.engine.begin() as connection:
            replay = self._replay(
                connection, context, "patchInventoryRecommendation", key, digest
            )
            if replay is not None:
                return RecommendationView.model_validate(replay)
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.inventory_recommendation)
                    .where(
                        store.inventory_recommendation.c.environment_id
                        == scope["environment"],
                        store.inventory_recommendation.c.organization_id
                        == scope["organization"],
                        store.inventory_recommendation.c.recommendation_id
                        == str(recommendation_id),
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise OperationsFailure(
                    404, "RECOMMENDATION_UNAVAILABLE", "当前范围没有对应处置建议"
                )
            if str(row["version"]) != expected_version:
                raise OperationsFailure(409, "RESOURCE_VERSION_CONFLICT", "处置建议已被更新")
            status = RecommendationStatus(str(row["status"]))
            if status is not RecommendationStatus.PENDING:
                raise OperationsFailure(
                    409, "RECOMMENDATION_STATE_BLOCKED", "当前建议状态不允许修改"
                )
            fact = self.inventory_source.read(context, self._uuid(row["case_id"]))
            if fact.source_version != str(row["snapshot_version"]):
                raise OperationsFailure(
                    409,
                    "RECOMMENDATION_STALE",
                    "库存源数据已经变化，需要重新计算建议",
                )
            now = datetime.now(UTC)
            confirmed = body.intent == "confirm"
            connection.execute(
                update(store.inventory_recommendation)
                .where(
                    store.inventory_recommendation.c.environment_id == scope["environment"],
                    store.inventory_recommendation.c.organization_id == scope["organization"],
                    store.inventory_recommendation.c.recommendation_id
                    == str(recommendation_id),
                )
                .values(
                    version=int(row["version"]) + 1,
                    quantity=body.quantity,
                    modification_reason=body.reason,
                    status=(
                        RecommendationStatus.CONFIRMED.value
                        if confirmed
                        else RecommendationStatus.PENDING.value
                    ),
                    confirmed_by=str(context.initiator_id) if confirmed else None,
                    confirmed_name=actor_name if confirmed else None,
                    confirmed_at=now if confirmed else None,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=recommendation_id,
                event_type=(
                    "confirmInventoryRecommendation"
                    if confirmed
                    else "updateInventoryRecommendation"
                ),
                object_ref=f"inventory_recommendation/{recommendation_id}",
                object_version=int(row["version"]) + 1,
                evidence=[fact.source_version, body.reason],
            )
            view = self._recommendation_view(
                self._recommendation_row(connection, scope, recommendation_id), fact
            )
            self._remember(
                connection,
                context,
                operation="patchInventoryRecommendation",
                key=key,
                digest=digest,
                resource_id=recommendation_id,
                version=int(row["version"]) + 1,
                response=view.model_dump(mode="json"),
            )
            return view

    # 审批与时效

    def list_approvers(
        self, context: TrustedExecutionContext, case_id: UUID
    ) -> list[ApproverOptionView]:
        self._require_action(context, "inventory.approval.create")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            self._exception_row(connection, scope, case_id, for_update=False)
        options = self.approval_authority.approvers(context, case_id)
        if not options:
            raise OperationsFailure(
                503, "APPROVER_DIRECTORY_UNAVAILABLE", "原审批系统没有返回可用审批岗位"
            )
        return [
            ApproverOptionView(
                approver_id=item.approver_id,
                approver_name=item.approver_name,
                position=item.position,
            )
            for item in options
        ]

    def create_approval(
        self,
        context: TrustedExecutionContext,
        body: ApprovalCreateInput,
        key: str,
        actor_name: str,
    ) -> ApprovalView:
        self._require_action(context, "inventory.approval.create")
        digest = _digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            replay = self._replay(connection, context, "createInventoryApproval", key, digest)
            if replay is not None:
                return self._with_approval_runtime_link(ApprovalView.model_validate(replay))
            scope = self._scope(connection, context)
            recommendation = (
                connection.execute(
                    select(store.inventory_recommendation)
                    .where(
                        store.inventory_recommendation.c.environment_id
                        == scope["environment"],
                        store.inventory_recommendation.c.organization_id
                        == scope["organization"],
                        store.inventory_recommendation.c.recommendation_id
                        == str(body.recommendation_id),
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if recommendation is None:
                raise OperationsFailure(
                    404, "RECOMMENDATION_UNAVAILABLE", "当前范围没有对应处置建议"
                )
            if str(recommendation["version"]) != body.recommendation_version:
                raise OperationsFailure(409, "RESOURCE_VERSION_CONFLICT", "处置建议已被更新")
            status = RecommendationStatus(str(recommendation["status"]))
            if status is not RecommendationStatus.CONFIRMED:
                raise OperationsFailure(
                    409, "RECOMMENDATION_NOT_CONFIRMED", "处置建议尚未确认，不能提交审批"
                )
            case_id = self._uuid(recommendation["case_id"])
            fact = self.inventory_source.read(context, case_id)
            if fact.source_version != str(recommendation["snapshot_version"]):
                raise OperationsFailure(
                    409, "RECOMMENDATION_STALE", "库存源数据已经变化，需要重新计算建议"
                )
            now = datetime.now(UTC)
            if body.valid_until <= now:
                raise OperationsFailure(
                    422, "APPROVAL_EXPIRY_INVALID", "审批有效期必须晚于当前时点"
                )
            title: str | None = None
            if body.title is not None:
                title = body.title.strip()
                if not title:
                    raise OperationsFailure(422, "APPROVAL_TITLE_EMPTY", "申请名称不能为空")
            amount = (Decimal(str(recommendation["quantity"])) * fact.unit_price).quantize(
                Decimal("0.01")
            )
            submission = self.approval_authority.submit(
                context,
                fact=fact,
                quantity=Decimal(str(recommendation["quantity"])),
                unit=str(recommendation["unit"]),
                approver_id=body.approver_id,
                valid_until=body.valid_until,
                reason=body.reason,
            )
            if submission.valid_until <= now:
                raise OperationsFailure(
                    409, "APPROVAL_EXPIRY_INVALID", "原审批返回的有效期已经过期"
                )
            digest_value = self._approval_digest(
                case_id=case_id,
                recommendation_id=self._uuid(recommendation["recommendation_id"]),
                revision=int(recommendation["revision"]),
                quantity=Decimal(str(recommendation["quantity"])),
                unit=str(recommendation["unit"]),
                source_version=fact.source_version,
                approver_id=body.approver_id,
                valid_until=submission.valid_until,
            )
            connection.execute(
                update(store.approval_application)
                .where(
                    store.approval_application.c.environment_id == scope["environment"],
                    store.approval_application.c.organization_id == scope["organization"],
                    store.approval_application.c.recommendation_id
                    == str(body.recommendation_id),
                    store.approval_application.c.status == ApprovalStatus.PENDING.value,
                )
                .values(status=ApprovalStatus.SUPERSEDED.value, updated_at=now)
            )
            approval_id = store.new_id()
            connection.execute(
                store.approval_application.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    approval_id=str(approval_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.initiator_id),
                    updated_at=now,
                    case_id=str(case_id),
                    recommendation_id=str(body.recommendation_id),
                    recommendation_revision=int(recommendation["revision"]),
                    approval_number=submission.approval_number,
                    quantity=Decimal(str(recommendation["quantity"])),
                    unit=str(recommendation["unit"]),
                    unit_price=fact.unit_price,
                    amount=amount,
                    applicant_id=str(context.initiator_id),
                    applicant_name=actor_name,
                    approver_id=str(body.approver_id),
                    approver_name=body.approver_name,
                    title=title,
                    original_flow=body.original_flow,
                    reason=body.reason,
                    valid_until=submission.valid_until,
                    parameter_digest=digest_value,
                    status=ApprovalStatus.PENDING.value,
                    decision=None,
                    decision_reason=None,
                    decided_at=None,
                    decided_by=None,
                    decided_name=None,
                    authority_ref=None,
                    external_ref=submission.external_ref,
                    resource_check=submission.resource_check,
                    submitted_at=submission.submitted_at,
                )
            )
            connection.execute(
                update(store.inventory_exception)
                .where(
                    store.inventory_exception.c.environment_id == scope["environment"],
                    store.inventory_exception.c.organization_id == scope["organization"],
                    store.inventory_exception.c.case_id == str(case_id),
                )
                .values(
                    status=InventoryStatus.PENDING_APPROVAL.value,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=approval_id,
                event_type="createInventoryApproval",
                object_ref=f"inventory_approval/{approval_id}",
                object_version=1,
                evidence=[submission.external_ref, digest_value],
            )
            view = self._approval_view(
                self._approval_row(connection, scope, approval_id), fact, now
            )
            self._remember(
                connection,
                context,
                operation="createInventoryApproval",
                key=key,
                digest=digest,
                resource_id=approval_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
        if self.on_approval_created is not None:
            linked = self.on_approval_created(context, view, fact)
            if linked is not None:
                view = view.model_copy(update={"run_id": linked[0], "wait_id": linked[1]})
        return view

    def _approval_digest(
        self,
        *,
        case_id: UUID,
        recommendation_id: UUID,
        revision: int,
        quantity: Decimal,
        unit: str,
        source_version: str,
        approver_id: UUID,
        valid_until: datetime,
    ) -> str:
        return _digest(
            {
                "case_id": str(case_id),
                "recommendation_id": str(recommendation_id),
                "recommendation_revision": revision,
                "quantity": decimal_text(quantity),
                "unit": unit,
                "source_version": source_version,
                "approver_id": str(approver_id),
                "valid_until": valid_until.astimezone(UTC).isoformat(),
            }
        )

    def _approval_row(
        self, connection: Connection, scope: dict[str, str], approval_id: UUID
    ) -> RowMapping:
        row = (
            connection.execute(
                select(store.approval_application).where(
                    store.approval_application.c.environment_id == scope["environment"],
                    store.approval_application.c.organization_id == scope["organization"],
                    store.approval_application.c.approval_id == str(approval_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise OperationsFailure(404, "APPROVAL_UNAVAILABLE", "当前范围没有对应审批申请")
        return row

    def _timeliness_state(
        self, row: RowMapping, fact: InventoryFact, now: datetime
    ) -> tuple[TimelinessState, str | None]:
        status = ApprovalStatus(str(row["status"]))
        if status is ApprovalStatus.CANCELLED:
            return TimelinessState.CANCELLED, None
        if status is ApprovalStatus.REJECTED:
            return TimelinessState.REJECTED, None
        if status is ApprovalStatus.SUPERSEDED:
            return TimelinessState.SUPERSEDED, None
        if status is ApprovalStatus.EXPIRED:
            return TimelinessState.EXPIRED, None
        current = self._approval_digest(
            case_id=self._uuid(row["case_id"]),
            recommendation_id=self._uuid(row["recommendation_id"]),
            revision=int(row["recommendation_revision"]),
            quantity=Decimal(str(row["quantity"])),
            unit=str(row["unit"]),
            source_version=fact.source_version,
            approver_id=self._uuid(row["approver_id"]),
            valid_until=self._time(row["valid_until"]),
        )
        if self._time(row["valid_until"]) <= now:
            return TimelinessState.EXPIRED, current
        if current != str(row["parameter_digest"]):
            return TimelinessState.PARAMETERS_CHANGED, current
        if status is ApprovalStatus.PENDING:
            return TimelinessState.AWAITING_DECISION, current
        return TimelinessState.VALID, current

    def _approval_view(
        self, row: RowMapping, fact: InventoryFact, now: datetime
    ) -> ApprovalView:
        status = ApprovalStatus(str(row["status"]))
        timeliness, _ = self._timeliness_state(row, fact, now)
        approved_quantity = (
            decimal_text(row["quantity"]) if status is ApprovalStatus.APPROVED else None
        )
        env_id = self._uuid(row["environment_id"])
        org_id = self._uuid(row["organization_id"])
        approval_id = self._uuid(row["approval_id"])
        linked = (
            self.approval_runtime_link(env_id, org_id, approval_id)
            if self.approval_runtime_link is not None
            else None
        )
        return ApprovalView(
            environment_id=env_id,
            organization_id=org_id,
            approval_id=approval_id,
            case_id=self._uuid(row["case_id"]),
            recommendation_id=self._uuid(row["recommendation_id"]),
            recommendation_revision=str(row["recommendation_revision"]),
            approval_number=str(row["approval_number"]),
            version=str(row["version"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            updated_at=self._time(row["updated_at"]),
            quantity=decimal_text(row["quantity"]),
            unit=str(row["unit"]),
            unit_price=decimal_text(row["unit_price"]),
            amount=decimal_text(row["amount"]),
            applicant_id=self._uuid(row["applicant_id"]),
            applicant_name=str(row["applicant_name"]),
            approver_id=self._uuid(row["approver_id"]),
            approver_name=str(row["approver_name"]),
            title=None if row["title"] is None else str(row["title"]),
            original_flow=str(row["original_flow"]),
            reason=str(row["reason"]),
            valid_until=self._time(row["valid_until"]),
            parameter_digest=str(row["parameter_digest"]),
            status=status.value,
            status_label=APPROVAL_LABELS[status],
            decision=None if row["decision"] is None else str(row["decision"]),
            decision_reason=(
                None if row["decision_reason"] is None else str(row["decision_reason"])
            ),
            decided_at=(
                None if row["decided_at"] is None else self._time(row["decided_at"])
            ),
            decided_by=(
                None if row["decided_by"] is None else self._uuid(row["decided_by"])
            ),
            decided_name=(
                None if row["decided_name"] is None else str(row["decided_name"])
            ),
            authority_ref=(
                None if row["authority_ref"] is None else str(row["authority_ref"])
            ),
            external_ref=str(row["external_ref"]),
            resource_check=str(row["resource_check"]),
            submitted_at=self._time(row["submitted_at"]),
            timeliness=timeliness.value,
            timeliness_label=TIMELINESS_LABELS[timeliness],
            can_decide=status is ApprovalStatus.PENDING and timeliness in {
                TimelinessState.AWAITING_DECISION,
                TimelinessState.VALID,
            },
            can_cancel=status is ApprovalStatus.PENDING,
            can_resubmit=timeliness in {
                TimelinessState.EXPIRED,
                TimelinessState.PARAMETERS_CHANGED,
                TimelinessState.REJECTED,
            },
            current_stock=decimal_text(fact.current_stock),
            safety_stock=decimal_text(fact.safety_stock),
            approved_quantity=approved_quantity,
            case_number=fact.case_number,
            run_id=None if linked is None else linked[0],
            wait_id=None if linked is None else linked[1],
        )

    def sync_exception_status(
        self,
        context: TrustedExecutionContext,
        case_id: UUID,
        next_status: InventoryStatus,
    ) -> None:
        self._require_action(context, "inventory.read")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._exception_row(connection, scope, case_id, for_update=True)
            if str(row["status"]) == next_status.value:
                return
            next_version = int(row["version"]) + 1
            connection.execute(
                update(store.inventory_exception)
                .where(
                    store.inventory_exception.c.environment_id == scope["environment"],
                    store.inventory_exception.c.organization_id == scope["organization"],
                    store.inventory_exception.c.case_id == str(case_id),
                )
                .values(status=next_status.value, version=next_version, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=case_id,
                event_type="syncInventoryStatus",
                object_ref=f"inventory_exception/{case_id}",
                object_version=next_version,
                evidence=[next_status.value],
            )

    def _with_approval_runtime_link(self, approval: ApprovalView) -> ApprovalView:
        if approval.run_id is not None or self.approval_runtime_link is None:
            return approval
        linked = self.approval_runtime_link(
            approval.environment_id, approval.organization_id, approval.approval_id
        )
        if linked is None:
            return approval
        run_id, wait_id = linked
        return approval.model_copy(update={"run_id": run_id, "wait_id": wait_id})

    def get_approval(
        self, context: TrustedExecutionContext, approval_id: UUID
    ) -> ApprovalView:
        self._require_action(context, "inventory.approval.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = self._approval_row(connection, scope, approval_id)
            fact = self.inventory_source.read(context, self._uuid(row["case_id"]))
            view = self._approval_view(row, fact, datetime.now(UTC))
        return self._with_approval_runtime_link(view)

    def decide_approval(
        self,
        context: TrustedExecutionContext,
        approval_id: UUID,
        body: ApprovalDecisionInput,
        expected_version: str | None,
        key: str,
        actor_name: str,
    ) -> ApprovalView:
        self._require_action(context, "inventory.approval.decide")
        if expected_version is None:
            raise OperationsFailure(428, "VERSION_REQUIRED", "当前动作需要指定资源版本")
        digest = _digest(
            {
                "approval_id": str(approval_id),
                "decision": body.decision,
                "reason": body.reason,
                "authority_ref": body.authority_ref,
                "expected_version": expected_version,
            }
        )
        with self.engine.begin() as connection:
            replay = self._replay(connection, context, "decideInventoryApproval", key, digest)
            if replay is not None:
                return ApprovalView.model_validate(replay)
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.approval_application)
                    .where(
                        store.approval_application.c.environment_id == scope["environment"],
                        store.approval_application.c.organization_id
                        == scope["organization"],
                        store.approval_application.c.approval_id == str(approval_id),
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise OperationsFailure(404, "APPROVAL_UNAVAILABLE", "当前范围没有对应审批申请")
            if str(row["version"]) != expected_version:
                raise OperationsFailure(409, "RESOURCE_VERSION_CONFLICT", "审批申请已被更新")
            if ApprovalStatus(str(row["status"])) is not ApprovalStatus.PENDING:
                raise OperationsFailure(409, "APPROVAL_STATE_BLOCKED", "当前审批状态不允许决定")
            now = datetime.now(UTC)
            fact = self.inventory_source.read(context, self._uuid(row["case_id"]))
            timeliness, _ = self._timeliness_state(row, fact, now)
            if timeliness is TimelinessState.EXPIRED:
                raise OperationsFailure(409, "APPROVAL_EXPIRED", "审批已超过有效期")
            if timeliness is TimelinessState.PARAMETERS_CHANGED:
                raise OperationsFailure(
                    409, "APPROVAL_PARAMETERS_CHANGED", "审批参数与当前库存不一致"
                )
            record = self.approval_authority.decide(
                context,
                external_ref=str(row["external_ref"]),
                decision=body.decision,
                reason=body.reason,
                authority_ref=body.authority_ref,
            )
            outcome = (
                ApprovalStatus.APPROVED
                if record.decision == "approve"
                else ApprovalStatus.REJECTED
            )
            connection.execute(
                update(store.approval_application)
                .where(
                    store.approval_application.c.environment_id == scope["environment"],
                    store.approval_application.c.organization_id == scope["organization"],
                    store.approval_application.c.approval_id == str(approval_id),
                )
                .values(
                    version=int(row["version"]) + 1,
                    status=outcome.value,
                    decision=record.decision,
                    decision_reason=record.reason,
                    decided_at=record.decided_at,
                    decided_by=str(context.initiator_id),
                    decided_name=actor_name,
                    authority_ref=record.authority_ref,
                    updated_at=now,
                )
            )
            connection.execute(
                update(store.inventory_exception)
                .where(
                    store.inventory_exception.c.environment_id == scope["environment"],
                    store.inventory_exception.c.organization_id == scope["organization"],
                    store.inventory_exception.c.case_id == str(row["case_id"]),
                )
                .values(
                    status=(
                        InventoryStatus.APPROVED.value
                        if outcome is ApprovalStatus.APPROVED
                        else InventoryStatus.RETURNED.value
                    ),
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=approval_id,
                event_type="decideInventoryApproval",
                object_ref=f"inventory_approval/{approval_id}",
                object_version=int(row["version"]) + 1,
                evidence=[record.authority_ref, body.reason],
            )
            view = self._approval_view(
                self._approval_row(connection, scope, approval_id), fact, now
            )
            self._remember(
                connection,
                context,
                operation="decideInventoryApproval",
                key=key,
                digest=digest,
                resource_id=approval_id,
                version=int(row["version"]) + 1,
                response=view.model_dump(mode="json"),
            )
            return view

    def cancel_approval(
        self,
        context: TrustedExecutionContext,
        approval_id: UUID,
        body: ApprovalCancelInput,
        expected_version: str | None,
        key: str,
    ) -> ApprovalView:
        self._require_action(context, "inventory.approval.cancel")
        if expected_version is None:
            raise OperationsFailure(428, "VERSION_REQUIRED", "当前动作需要指定资源版本")
        digest = _digest(
            {
                "approval_id": str(approval_id),
                "reason": body.reason,
                "expected_version": expected_version,
            }
        )
        with self.engine.begin() as connection:
            replay = self._replay(connection, context, "cancelInventoryApproval", key, digest)
            if replay is not None:
                return ApprovalView.model_validate(replay)
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.approval_application)
                    .where(
                        store.approval_application.c.environment_id == scope["environment"],
                        store.approval_application.c.organization_id
                        == scope["organization"],
                        store.approval_application.c.approval_id == str(approval_id),
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise OperationsFailure(404, "APPROVAL_UNAVAILABLE", "当前范围没有对应审批申请")
            if self._uuid(row["applicant_id"]) != context.initiator_id:
                raise OperationsFailure(403, "APPROVAL_CANCEL_DENIED", "只有申请人可以取消申请")
            if str(row["version"]) != expected_version:
                raise OperationsFailure(409, "RESOURCE_VERSION_CONFLICT", "审批申请已被更新")
            if ApprovalStatus(str(row["status"])) is not ApprovalStatus.PENDING:
                raise OperationsFailure(409, "APPROVAL_STATE_BLOCKED", "当前审批状态不允许取消")
            now = datetime.now(UTC)
            fact = self.inventory_source.read(context, self._uuid(row["case_id"]))
            connection.execute(
                update(store.approval_application)
                .where(
                    store.approval_application.c.environment_id == scope["environment"],
                    store.approval_application.c.organization_id == scope["organization"],
                    store.approval_application.c.approval_id == str(approval_id),
                )
                .values(
                    version=int(row["version"]) + 1,
                    status=ApprovalStatus.CANCELLED.value,
                    decision_reason=body.reason,
                    updated_at=now,
                )
            )
            connection.execute(
                update(store.inventory_exception)
                .where(
                    store.inventory_exception.c.environment_id == scope["environment"],
                    store.inventory_exception.c.organization_id == scope["organization"],
                    store.inventory_exception.c.case_id == str(row["case_id"]),
                )
                .values(status=InventoryStatus.PENDING.value, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=approval_id,
                event_type="cancelInventoryApproval",
                object_ref=f"inventory_approval/{approval_id}",
                object_version=int(row["version"]) + 1,
                evidence=[body.reason],
            )
            view = self._approval_view(
                self._approval_row(connection, scope, approval_id), fact, now
            )
            self._remember(
                connection,
                context,
                operation="cancelInventoryApproval",
                key=key,
                digest=digest,
                resource_id=approval_id,
                version=int(row["version"]) + 1,
                response=view.model_dump(mode="json"),
            )
            return view

    def timeliness(
        self, context: TrustedExecutionContext, approval_id: UUID
    ) -> TimelinessView:
        self._require_action(context, "inventory.approval.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = self._approval_row(connection, scope, approval_id)
            fact = self.inventory_source.read(context, self._uuid(row["case_id"]))
        now = datetime.now(UTC)
        state, current_digest = self._timeliness_state(row, fact, now)
        approved_quantity = (
            decimal_text(row["quantity"])
            if ApprovalStatus(str(row["status"])) is ApprovalStatus.APPROVED
            else None
        )
        return TimelinessView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            approval_id=self._uuid(row["approval_id"]),
            case_id=self._uuid(row["case_id"]),
            recommendation_id=self._uuid(row["recommendation_id"]),
            state=state.value,
            label=TIMELINESS_LABELS[state],
            description=self._timeliness_description(state),
            approval_number=str(row["approval_number"]),
            approved_quantity=approved_quantity,
            current_stock=decimal_text(fact.current_stock),
            safety_stock=decimal_text(fact.safety_stock),
            expires_at=self._time(row["valid_until"]),
            parameter_digest=str(row["parameter_digest"]),
            current_digest=current_digest,
            recovery_route="I05" if state in {
                TimelinessState.EXPIRED,
                TimelinessState.PARAMETERS_CHANGED,
                TimelinessState.REJECTED,
            } else "I06",
            can_resubmit=state in {
                TimelinessState.EXPIRED,
                TimelinessState.PARAMETERS_CHANGED,
                TimelinessState.REJECTED,
            },
            checked_at=now,
        )

    @staticmethod
    def _timeliness_description(state: TimelinessState) -> str:
        descriptions = {
            TimelinessState.VALID: "审批参数、有效期与当前库存一致，可以继续核查执行条件。",
            TimelinessState.EXPIRED: "审批已超过有效期，需要核对最新库存与数量后重新发起审批。",
            TimelinessState.PARAMETERS_CHANGED: "库存或数量已经变化，当前审批不能继续执行。",
            TimelinessState.AWAITING_DECISION: "原审批岗位尚未返回决定，保持待审批。",
            TimelinessState.REJECTED: "原审批已经拒绝本次申请，保留决定与责任。",
            TimelinessState.CANCELLED: "申请人已取消本次申请，未继续执行。",
            TimelinessState.SUPERSEDED: "已有新的申请版本，原申请保留追溯。",
        }
        return descriptions[state]

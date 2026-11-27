from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.operations.models import (
    AnalysisIssueInput,
    AnalysisIssuePage,
    AnalysisIssueView,
    ApprovalCancelInput,
    ApprovalCreateInput,
    ApprovalDecisionInput,
    ApprovalView,
    ApproverOptionView,
    InventoryExceptionPage,
    InventoryExceptionView,
    InventoryStatus,
    InventorySummaryView,
    InventorySyncView,
    IssueStatus,
    MetricDetailView,
    MetricExplainInput,
    MetricExplainView,
    MetricQueryInput,
    MetricReportView,
    RecommendationCreateInput,
    RecommendationPatchInput,
    RecommendationView,
    TimelinessView,
)
from senly.operations.service import (
    ApprovalAuthority,
    ApprovalRuntimeLink,
    InventorySource,
    MetricDefinitions,
    MetricExplainer,
    MetricSource,
    OnApprovalCreated,
    OnIssueCreated,
    Operations,
    OperationsFailure,
    PrincipalName,
    RecommendationAdvisor,
)

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]
ExpectedVersion = Annotated[str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')]


def install_operations(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    metric_source: MetricSource,
    inventory_source: InventorySource,
    approval_authority: ApprovalAuthority,
    authorize: Authorize,
    display_name: Callable[[AuthenticatedIdentity], str] | None = None,
    principal_name: PrincipalName | None = None,
    recommendation_advisor: RecommendationAdvisor | None = None,
    on_approval_created: OnApprovalCreated | None = None,
    approval_runtime_link: ApprovalRuntimeLink | None = None,
    metric_explainer: MetricExplainer | None = None,
    metric_definitions: MetricDefinitions | None = None,
    on_issue_created: OnIssueCreated | None = None,
    ensure_tables: bool = False,
) -> Operations:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("operations 需要 SQLAlchemy Engine")
    if ensure_tables:
        from senly.operations import store

        store.ensure_schema(engine)
    service = Operations(
        engine,
        audit,
        policies,
        metric_source=metric_source,
        inventory_source=inventory_source,
        approval_authority=approval_authority,
        principal_name=principal_name,
        recommendation_advisor=recommendation_advisor,
        on_approval_created=on_approval_created,
        approval_runtime_link=approval_runtime_link,
        metric_explainer=metric_explainer,
        metric_definitions=metric_definitions,
        on_issue_created=on_issue_created,
    )

    def principal_label(identity: AuthenticatedIdentity) -> str:
        return str(identity.principal_id)

    name_of: Callable[[AuthenticatedIdentity], str] = display_name or principal_label
    router = APIRouter()

    @application.exception_handler(OperationsFailure)
    async def operations_failure(
        request: Request, error: OperationsFailure
    ) -> JSONResponse:
        action = RecoveryAction.READ_CURRENT
        if error.status_code == 403:
            action = RecoveryAction.REAUTHENTICATE
        elif error.status_code == 503:
            action = RecoveryAction.CONTACT_OWNER
        elif error.status_code == 428:
            action = RecoveryAction.READ_CURRENT
        envelope = ErrorEnvelope(
            code=error.code,
            request_id=request.state.request_id,
            message=error.message,
            recovery_action=action,
            retryable=False,
            related_refs=[],
        )
        return JSONResponse(envelope.model_dump(mode="json"), status_code=error.status_code)

    def context_for(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None,
        cookie: str | None,
        resource: UUID,
        action: str,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        del cookie
        authenticated, context = authorize(request, resource, action, credentials)
        if context.action != action:
            raise OperationsFailure(403, "OPERATIONS_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    def etag(response: Response, version: str) -> None:
        response.headers["ETag"] = '"' + version + '"'

    def expected(header: str | None) -> str | None:
        return None if header is None else header[1:-1]

    @router.post(
        "/api/v1/metrics/query",
        response_model=MetricReportView,
        operation_id="queryMetricReport",
        openapi_extra={"x-permission": "metric.read"},
    )
    def query_metrics(
        body: MetricQueryInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> MetricReportView:
        _, context = context_for(request, credentials, cookie, COLLECTION_RESOURCE, "metric.read")
        return service.query_metrics(context, body)

    @router.post(
        "/api/v1/metrics/explain",
        response_model=MetricExplainView,
        operation_id="explainMetricReport",
        openapi_extra={"x-permission": "metric.read"},
    )
    def explain_metric(
        body: MetricExplainInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> MetricExplainView:
        _, context = context_for(request, credentials, cookie, COLLECTION_RESOURCE, "metric.read")
        return service.explain_metric(context, body)

    @router.get(
        "/api/v1/metrics/{metric_code}",
        response_model=MetricDetailView,
        operation_id="getMetricDetail",
        openapi_extra={"x-permission": "metric.read"},
    )
    def metric_detail(
        metric_code: Annotated[str, Path(pattern="^[a-z0-9_]+$")],
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        query: UUID | None = None,
    ) -> MetricDetailView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "metric.read"
        )
        return service.metric_detail(context, metric_code, query)

    @router.get(
        "/api/v1/analysis/issues",
        response_model=AnalysisIssuePage,
        operation_id="listAnalysisIssues",
        openapi_extra={"x-permission": "analysis.issue.read"},
    )
    def list_issues(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: IssueStatus | None = None,
        metric_code: Annotated[str | None, Query(max_length=64)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> AnalysisIssuePage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "analysis.issue.read"
        )
        return service.list_issues(
            context,
            status=status,
            metric_code=metric_code,
            query=query,
            cursor=cursor,
            limit=limit,
        )

    @router.post(
        "/api/v1/analysis/issues",
        response_model=AnalysisIssueView,
        status_code=201,
        operation_id="createAnalysisIssue",
        openapi_extra={"x-permission": "analysis.issue.create"},
    )
    def create_issue(
        body: AnalysisIssueInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> AnalysisIssueView:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "analysis.issue.create"
        )
        view = service.create_issue(context, body, key, name_of(authenticated))
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/analysis/issues/{issue_id}",
        response_model=AnalysisIssueView,
        operation_id="getAnalysisIssue",
        openapi_extra={"x-permission": "analysis.issue.read"},
    )
    def get_issue(
        issue_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> AnalysisIssueView:
        _, context = context_for(
            request, credentials, cookie, issue_id, "analysis.issue.read"
        )
        return service.get_issue(context, issue_id)

    @router.post(
        "/api/v1/inventory/exceptions/sync",
        response_model=InventorySyncView,
        operation_id="syncInventoryExceptions",
        openapi_extra={"x-permission": "inventory.sync"},
    )
    def sync_inventory(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> InventorySyncView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "inventory.sync"
        )
        return service.sync_inventory(context)

    @router.get(
        "/api/v1/inventory/exceptions/summary",
        response_model=InventorySummaryView,
        operation_id="summarizeInventoryExceptions",
        openapi_extra={"x-permission": "inventory.read"},
    )
    def summarize_inventory(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> InventorySummaryView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "inventory.read"
        )
        return service.exception_summary(context)

    @router.get(
        "/api/v1/inventory/exceptions",
        response_model=InventoryExceptionPage,
        operation_id="listInventoryExceptions",
        openapi_extra={"x-permission": "inventory.read"},
    )
    def list_inventory(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: InventoryStatus | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 8,
    ) -> InventoryExceptionPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "inventory.read"
        )
        return service.list_exceptions(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.get(
        "/api/v1/inventory/exceptions/{case_id}",
        response_model=InventoryExceptionView,
        operation_id="getInventoryException",
        openapi_extra={"x-permission": "inventory.read"},
    )
    def get_inventory(
        case_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> InventoryExceptionView:
        _, context = context_for(request, credentials, cookie, case_id, "inventory.read")
        return service.get_exception(context, case_id)

    @router.post(
        "/api/v1/inventory/exceptions/{case_id}/recommendations",
        response_model=RecommendationView,
        status_code=201,
        operation_id="createInventoryRecommendation",
        openapi_extra={"x-permission": "inventory.recommendation.write"},
    )
    def create_recommendation(
        case_id: UUID,
        body: RecommendationCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> RecommendationView:
        _, context = context_for(
            request, credentials, cookie, case_id, "inventory.recommendation.write"
        )
        view = service.create_recommendation(context, case_id, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/inventory/recommendations/{recommendation_id}",
        response_model=RecommendationView,
        operation_id="getInventoryRecommendation",
        openapi_extra={"x-permission": "inventory.recommendation.read"},
    )
    def get_recommendation(
        recommendation_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> RecommendationView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            recommendation_id,
            "inventory.recommendation.read",
        )
        return service.get_recommendation(context, recommendation_id)

    @router.patch(
        "/api/v1/inventory/recommendations/{recommendation_id}",
        response_model=RecommendationView,
        operation_id="patchInventoryRecommendation",
        openapi_extra={"x-permission": "inventory.recommendation.write"},
    )
    def patch_recommendation(
        recommendation_id: UUID,
        body: RecommendationPatchInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> RecommendationView:
        authenticated, context = context_for(
            request,
            credentials,
            cookie,
            recommendation_id,
            "inventory.recommendation.write",
        )
        view = service.patch_recommendation(
            context,
            recommendation_id,
            body,
            expected(if_match),
            key,
            name_of(authenticated),
        )
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/inventory/exceptions/{case_id}/approvers",
        response_model=list[ApproverOptionView],
        operation_id="listInventoryApprovers",
        openapi_extra={"x-permission": "inventory.approval.create"},
    )
    def list_approvers(
        case_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> list[ApproverOptionView]:
        _, context = context_for(
            request, credentials, cookie, case_id, "inventory.approval.create"
        )
        return service.list_approvers(context, case_id)

    @router.post(
        "/api/v1/inventory/approvals",
        response_model=ApprovalView,
        status_code=201,
        operation_id="createInventoryApproval",
        openapi_extra={"x-permission": "inventory.approval.create"},
    )
    def create_approval(
        body: ApprovalCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ApprovalView:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "inventory.approval.create"
        )
        view = service.create_approval(context, body, key, name_of(authenticated))
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/inventory/approvals/{approval_id}",
        response_model=ApprovalView,
        operation_id="getInventoryApproval",
        openapi_extra={"x-permission": "inventory.approval.read"},
    )
    def get_approval(
        approval_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ApprovalView:
        _, context = context_for(
            request, credentials, cookie, approval_id, "inventory.approval.read"
        )
        return service.get_approval(context, approval_id)

    @router.get(
        "/api/v1/inventory/approvals/{approval_id}/timeliness",
        response_model=TimelinessView,
        operation_id="getInventoryApprovalTimeliness",
        openapi_extra={"x-permission": "inventory.approval.read"},
    )
    def approval_timeliness(
        approval_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> TimelinessView:
        _, context = context_for(
            request, credentials, cookie, approval_id, "inventory.approval.read"
        )
        return service.timeliness(context, approval_id)

    @router.post(
        "/api/v1/inventory/approvals/{approval_id}/decisions",
        response_model=ApprovalView,
        operation_id="decideInventoryApproval",
        openapi_extra={"x-permission": "inventory.approval.decide"},
    )
    def decide_approval(
        approval_id: UUID,
        body: ApprovalDecisionInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ApprovalView:
        authenticated, context = context_for(
            request,
            credentials,
            cookie,
            approval_id,
            "inventory.approval.decide",
        )
        view = service.decide_approval(
            context,
            approval_id,
            body,
            expected(if_match),
            key,
            name_of(authenticated),
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/inventory/approvals/{approval_id}/cancel",
        response_model=ApprovalView,
        operation_id="cancelInventoryApproval",
        openapi_extra={"x-permission": "inventory.approval.cancel"},
    )
    def cancel_approval(
        approval_id: UUID,
        body: ApprovalCancelInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ApprovalView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            approval_id,
            "inventory.approval.cancel",
        )
        view = service.cancel_approval(
            context, approval_id, body, expected(if_match), key
        )
        etag(response, view.version)
        return view

    application.include_router(router)
    return service

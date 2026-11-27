from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.engine import Engine

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.recall import store
from senly.recall.models import (
    DisposalRecordInput,
    NoticeCreateInput,
    NoticePage,
    NoticeView,
    RecallAnalyzeView,
    RecallFailureCode,
    ResolveGapInput,
    ScopeConfirmInput,
    TaskAssignInput,
)
from senly.recall.service import OnTasksAssigned, RecallFailure, RecallService, ScopeAnalyzer

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]


def install_recall(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    principal_name: Callable[[UUID], str | None] | None = None,
    scope_analyzer: ScopeAnalyzer | None = None,
    on_tasks_assigned: OnTasksAssigned | None = None,
    ensure_tables: bool = False,
) -> RecallService:
    if not isinstance(engine, Engine):
        raise TypeError("recall 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = RecallService(
        engine,
        audit,
        policies,
        principal_name=principal_name,
        scope_analyzer=scope_analyzer,
        on_tasks_assigned=on_tasks_assigned,
    )
    router = APIRouter()

    @application.exception_handler(RecallFailure)
    async def recall_failure(request: Request, error: RecallFailure) -> JSONResponse:
        action = RecoveryAction.READ_CURRENT
        if error.status_code == 403:
            action = RecoveryAction.REAUTHENTICATE
        elif error.status_code == 503:
            action = RecoveryAction.CONTACT_OWNER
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
            raise RecallFailure(403, RecallFailureCode.DENIED.value, "当前请求超出授权动作")
        return authenticated, context

    @router.get(
        "/api/v1/recall/notices",
        response_model=NoticePage,
        operation_id="listRecallNotices",
        openapi_extra={"x-permission": "recall.notice.read"},
    )
    def list_notices(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query(max_length=32)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> NoticePage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "recall.notice.read"
        )
        return service.list_notices(context, status=status, query=query, cursor=cursor, limit=limit)

    @router.post(
        "/api/v1/recall/notices",
        response_model=NoticeView,
        status_code=201,
        operation_id="createRecallNotice",
        openapi_extra={"x-permission": "recall.notice.write"},
    )
    def create_notice(
        body: NoticeCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> NoticeView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "recall.notice.write"
        )
        return service.create_notice(context, body, key)

    @router.get(
        "/api/v1/recall/notices/{recall_id}",
        response_model=NoticeView,
        operation_id="getRecallNotice",
        openapi_extra={"x-permission": "recall.notice.read"},
    )
    def get_notice(
        recall_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> NoticeView:
        _, context = context_for(
            request, credentials, cookie, recall_id, "recall.notice.read"
        )
        return service.get_notice(context, str(recall_id))

    @router.post(
        "/api/v1/recall/notices/{recall_id}/resolve-gap",
        response_model=NoticeView,
        operation_id="resolveRecallGap",
        openapi_extra={"x-permission": "recall.scope.confirm"},
    )
    def resolve_gap(
        recall_id: UUID,
        body: ResolveGapInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> NoticeView:
        _, context = context_for(
            request, credentials, cookie, recall_id, "recall.scope.confirm"
        )
        return service.resolve_gap(context, str(recall_id), body, key)

    @router.post(
        "/api/v1/recall/notices/{recall_id}/confirm-scope",
        response_model=NoticeView,
        operation_id="confirmRecallScope",
        openapi_extra={"x-permission": "recall.scope.confirm"},
    )
    def confirm_scope(
        recall_id: UUID,
        body: ScopeConfirmInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> NoticeView:
        _, context = context_for(
            request, credentials, cookie, recall_id, "recall.scope.confirm"
        )
        return service.confirm_scope(context, str(recall_id), body, key)

    @router.post(
        "/api/v1/recall/notices/{recall_id}/assign",
        response_model=NoticeView,
        operation_id="assignRecallTasks",
        openapi_extra={"x-permission": "recall.task.assign"},
    )
    def assign_tasks(
        recall_id: UUID,
        body: TaskAssignInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> NoticeView:
        _, context = context_for(
            request, credentials, cookie, recall_id, "recall.task.assign"
        )
        return service.assign_tasks(context, str(recall_id), body, key)

    @router.post(
        "/api/v1/recall/tasks/{task_id}/disposal",
        response_model=NoticeView,
        operation_id="recordRecallDisposal",
        openapi_extra={"x-permission": "recall.disposal.record"},
    )
    def record_disposal(
        task_id: UUID,
        body: DisposalRecordInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> NoticeView:
        _, context = context_for(
            request, credentials, cookie, task_id, "recall.disposal.record"
        )
        return service.record_disposal(context, str(task_id), body, key)

    @router.post(
        "/api/v1/recall/notices/{recall_id}/analyze",
        response_model=RecallAnalyzeView,
        operation_id="analyzeRecallNotice",
        openapi_extra={"x-permission": "recall.notice.read"},
    )
    def analyze_notice(
        recall_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> RecallAnalyzeView:
        _, context = context_for(
            request, credentials, cookie, recall_id, "recall.notice.read"
        )
        return service.analyze_notice(context, str(recall_id))

    application.include_router(router)
    return service

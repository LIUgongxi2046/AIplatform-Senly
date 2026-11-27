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
from senly.support import store
from senly.support.models import (
    DraftReplyView,
    OrderFactsRefreshInput,
    ReplyConfirmInput,
    ReplyCreateInput,
    ReplyView,
    TicketPage,
    TicketView,
)
from senly.support.service import ReplyDrafter, Support, SupportFailure

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]


def install_support(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    principal_name: Callable[[UUID], str | None] | None = None,
    reply_drafter: ReplyDrafter | None = None,
    ensure_tables: bool = False,
) -> Support:
    if not isinstance(engine, Engine):
        raise TypeError("support 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = Support(
        engine, audit, policies, principal_name=principal_name, reply_drafter=reply_drafter
    )
    router = APIRouter()

    @application.exception_handler(SupportFailure)
    async def support_failure(request: Request, error: SupportFailure) -> JSONResponse:
        action = RecoveryAction.READ_CURRENT
        if error.status_code == 403:
            action = RecoveryAction.REAUTHENTICATE
        elif error.status_code in {502, 503, 501}:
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
            raise SupportFailure(403, "SUPPORT_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    @router.get(
        "/api/v1/support/tickets",
        response_model=TicketPage,
        operation_id="listSupportTickets",
        openapi_extra={"x-permission": "support.ticket.read"},
    )
    def list_tickets(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query(max_length=24)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 8,
    ) -> TicketPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "support.ticket.read"
        )
        return service.list_tickets(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.get(
        "/api/v1/support/tickets/{ticket_id}",
        response_model=TicketView,
        operation_id="getSupportTicket",
        openapi_extra={"x-permission": "support.ticket.read"},
    )
    def get_ticket(
        ticket_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> TicketView:
        _, context = context_for(
            request, credentials, cookie, ticket_id, "support.ticket.read"
        )
        return service.get_ticket(context, ticket_id)

    @router.post(
        "/api/v1/support/tickets/{ticket_id}/replies",
        response_model=ReplyView,
        status_code=201,
        operation_id="createSupportReply",
        openapi_extra={"x-permission": "support.reply.write"},
    )
    def create_reply(
        ticket_id: UUID,
        body: ReplyCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ReplyView:
        _, context = context_for(
            request, credentials, cookie, ticket_id, "support.reply.write"
        )
        return service.create_reply(context, ticket_id, body, key)

    @router.get(
        "/api/v1/support/replies/{reply_id}",
        response_model=ReplyView,
        operation_id="getSupportReply",
        openapi_extra={"x-permission": "support.reply.read"},
    )
    def get_reply(
        reply_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ReplyView:
        _, context = context_for(
            request, credentials, cookie, reply_id, "support.reply.read"
        )
        return service.get_reply(context, reply_id)

    @router.post(
        "/api/v1/support/replies/{reply_id}/confirm",
        response_model=ReplyView,
        operation_id="confirmSupportReply",
        openapi_extra={"x-permission": "support.reply.confirm"},
    )
    def confirm_reply(
        reply_id: UUID,
        body: ReplyConfirmInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ReplyView:
        _, context = context_for(
            request, credentials, cookie, reply_id, "support.reply.confirm"
        )
        return service.confirm_reply(context, reply_id, body, key)

    @router.get(
        "/api/v1/support/replies/{reply_id}/result",
        response_model=ReplyView,
        operation_id="getSupportReplyResult",
        openapi_extra={"x-permission": "support.reply.read"},
    )
    def reply_result(
        reply_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ReplyView:
        _, context = context_for(
            request, credentials, cookie, reply_id, "support.reply.read"
        )
        return service.reply_result(context, reply_id)

    @router.post(
        "/api/v1/support/tickets/{ticket_id}/refresh-facts",
        response_model=TicketView,
        operation_id="refreshSupportOrderFacts",
        openapi_extra={"x-permission": "support.reply.write"},
    )
    def refresh_facts(
        ticket_id: UUID,
        body: OrderFactsRefreshInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> TicketView:
        _, context = context_for(
            request, credentials, cookie, ticket_id, "support.reply.write"
        )
        return service.refresh_order_facts(context, ticket_id, body, key)

    @router.post(
        "/api/v1/support/replies/{reply_id}/query-receipt",
        response_model=ReplyView,
        operation_id="querySupportReplyReceipt",
        openapi_extra={"x-permission": "support.reply.read"},
    )
    def query_receipt(
        reply_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ReplyView:
        _, context = context_for(
            request, credentials, cookie, reply_id, "support.reply.read"
        )
        return service.query_receipt(context, reply_id, key)

    @router.post(
        "/api/v1/support/tickets/{ticket_id}/draft-reply",
        response_model=DraftReplyView,
        operation_id="draftSupportReply",
        openapi_extra={"x-permission": "support.reply.write"},
    )
    def draft_reply(
        ticket_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> DraftReplyView:
        _, context = context_for(
            request, credentials, cookie, ticket_id, "support.reply.write"
        )
        return service.draft_reply(context, ticket_id)

    application.include_router(router)
    return service

from collections.abc import Callable
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.identity.models import TrustedExecutionContext

from .errors import ConversationFailure
from .models import (
    CancelRetrievalInput,
    ConversationSummary,
    CreateThreadInput,
    FeedbackCloseInput,
    FeedbackInput,
    FeedbackView,
    HandoffActionInput,
    HandoffCreateInput,
    HandoffPage,
    HandoffRecipientPage,
    HandoffView,
    ReferenceView,
    RetrievalInput,
    RetrievalPage,
    RetrievalView,
    SearchPage,
    SourcePage,
    ThreadDetail,
    ThreadPage,
    ThreadView,
    TurnInput,
    TurnResult,
)
from .service import ConversationService

type Authority = Callable[[Request, UUID | None, str], TrustedExecutionContext]
type IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


def install_conversation(
    application: FastAPI,
    service: ConversationService,
    authority: Authority,
) -> None:
    @application.exception_handler(ConversationFailure)
    async def conversation_error(request: Request, error: ConversationFailure) -> JSONResponse:
        return JSONResponse(
            ErrorEnvelope(
                code=error.code,
                request_id=request.state.request_id,
                message=str(error),
                recovery_action=RecoveryAction.READ_CURRENT,
                retryable=False,
                related_refs=[],
            ).model_dump(mode="json"),
            status_code=error.status_code,
        )

    router = APIRouter(prefix="/api/v1/conversation")

    def bound(request: Request) -> ConversationService:
        return ConversationService(
            service.engine,
            lambda resource, action: authority(request, resource, action),
            service.audit,
            service.permissions,
            service.answer_generator,
        )

    @router.get("/threads", response_model=ThreadPage, operation_id="listConversationThreads")
    def list_threads(
        request: Request,
        query: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 8,
    ) -> ThreadPage:
        context = authority(request, None, "conversation.read")
        return bound(request).list_threads(context, query=query, cursor=cursor, limit=limit)

    @router.post(
        "/threads",
        response_model=ThreadView,
        status_code=201,
        operation_id="createConversationThread",
    )
    def create_thread(
        request: Request, body: CreateThreadInput, key: IdempotencyKey
    ) -> ThreadView:
        context = authority(request, None, "conversation.write")
        return bound(request).create_thread(body, key, context)

    @router.post("/threads/first-turn", response_model=TurnResult, status_code=201,
                 operation_id="createConversationFirstTurn")
    def first_turn(request: Request, body: TurnInput, key: IdempotencyKey) -> TurnResult:
        write_context = authority(request, None, "conversation.write")
        read_context = authority(request, body.document_id, "knowledge.read")
        conversation = bound(request)
        thread = conversation.create_thread(
            CreateThreadInput(title=body.question.strip()[:28], capability=body.capability),
            key, write_context,
        )
        return conversation.create_turn(write_context, read_context, thread.thread_id, body, key)

    @router.get(
        "/threads/{thread_id}",
        response_model=ThreadDetail,
        operation_id="getConversationThread",
    )
    def get_thread(request: Request, thread_id: UUID) -> ThreadDetail:
        context = authority(request, None, "conversation.read")
        return bound(request).get_thread(context, thread_id)

    @router.post(
        "/threads/{thread_id}/turns",
        response_model=TurnResult,
        status_code=201,
        operation_id="createConversationTurn",
    )
    def create_turn(
        request: Request, thread_id: UUID, body: TurnInput, key: IdempotencyKey
    ) -> TurnResult:
        write_context = authority(request, None, "conversation.write")
        read_context = authority(
            request,
            body.document_id,
            "knowledge.read",
        )
        return bound(request).create_turn(
            write_context, read_context, thread_id, body, key
        )

    @router.post(
        "/retrievals",
        response_model=RetrievalView,
        status_code=201,
        operation_id="runConversationRetrieval",
    )
    def run_retrieval(
        request: Request, body: RetrievalInput, key: IdempotencyKey
    ) -> RetrievalView:
        context = authority(request, body.document_id, "knowledge.read")
        return bound(request).run_retrieval(context, body, key)

    @router.get(
        "/retrievals",
        response_model=RetrievalPage,
        operation_id="listConversationRetrievals",
    )
    def list_retrievals(
        request: Request,
        thread_id: UUID | None = None,
        document_id: UUID | None = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> RetrievalPage:
        context = authority(request, None, "conversation.read")
        return bound(request).list_retrievals(
            context,
            thread_id=thread_id,
            document_id=document_id,
            cursor=cursor,
            limit=limit,
        )

    @router.get(
        "/retrievals/{retrieval_id}",
        response_model=RetrievalView,
        operation_id="getConversationRetrieval",
    )
    def get_retrieval(request: Request, retrieval_id: UUID) -> RetrievalView:
        context = authority(request, None, "conversation.read")
        return bound(request).get_retrieval(context, retrieval_id)

    @router.post(
        "/retrievals/{retrieval_id}/cancel",
        response_model=RetrievalView,
        operation_id="cancelConversationRetrieval",
    )
    def cancel_retrieval(
        request: Request, retrieval_id: UUID, body: CancelRetrievalInput
    ) -> RetrievalView:
        context = authority(request, None, "conversation.write")
        return bound(request).cancel_retrieval(context, retrieval_id, body)

    @router.get(
        "/references/{reference_id}",
        response_model=ReferenceView,
        operation_id="readConversationReference",
    )
    def read_reference(request: Request, reference_id: UUID) -> ReferenceView:
        context = authority(request, None, "conversation.read")
        return bound(request).read_reference(context, reference_id, download=False)

    @router.get(
        "/references/{reference_id}/download",
        response_class=PlainTextResponse,
        operation_id="downloadConversationReference",
    )
    def download_reference(request: Request, reference_id: UUID) -> PlainTextResponse:
        context = authority(request, None, "conversation.read")
        view = bound(request).read_reference(context, reference_id, download=True)
        filename = quote(view.title + ".txt")
        return PlainTextResponse(
            view.body,
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
                "X-Senly-Document-Version": view.doc_version,
            },
        )

    @router.post(
        "/feedback",
        response_model=FeedbackView,
        status_code=201,
        operation_id="submitConversationFeedback",
    )
    def submit_feedback(
        request: Request, body: FeedbackInput, key: IdempotencyKey
    ) -> FeedbackView:
        context = authority(request, None, "conversation.write")
        return bound(request).submit_feedback(context, body, key)

    @router.post(
        "/feedback/{feedback_id}/close",
        response_model=FeedbackView,
        operation_id="closeConversationFeedback",
    )
    def close_feedback(
        request: Request, feedback_id: UUID, body: FeedbackCloseInput
    ) -> FeedbackView:
        context = authority(request, None, "knowledge.review")
        return bound(request).close_feedback(context, feedback_id, body)

    @router.get(
        "/handoff-recipients",
        response_model=HandoffRecipientPage,
        operation_id="listConversationHandoffRecipients",
    )
    def handoff_recipients(request: Request) -> HandoffRecipientPage:
        context = authority(request, None, "conversation.read")
        return bound(request).handoff_recipients(context)

    @router.post(
        "/handoffs",
        response_model=HandoffView,
        status_code=201,
        operation_id="createConversationHandoff",
    )
    def create_handoff(
        request: Request, body: HandoffCreateInput, key: IdempotencyKey
    ) -> HandoffView:
        context = authority(request, None, "conversation.write")
        return bound(request).create_handoff(context, body, key)

    @router.get("/handoffs", response_model=HandoffPage, operation_id="listConversationHandoffs")
    def list_handoffs(
        request: Request,
        view: Annotated[str, Query(pattern="^(recipient|sender)$")] = "recipient",
        status: Annotated[str | None, Query(max_length=32)] = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> HandoffPage:
        context = authority(request, None, "conversation.read")
        return bound(request).list_handoffs(
            context, view=view, status=status, cursor=cursor, limit=limit
        )

    @router.get(
        "/handoffs/{handoff_id}",
        response_model=HandoffView,
        operation_id="getConversationHandoff",
    )
    def get_handoff(request: Request, handoff_id: UUID) -> HandoffView:
        context = authority(request, None, "conversation.read")
        return bound(request).get_handoff(context, handoff_id)

    @router.post(
        "/handoffs/{handoff_id}/accept",
        response_model=HandoffView,
        operation_id="acceptConversationHandoff",
    )
    def accept_handoff(
        request: Request, handoff_id: UUID, body: HandoffActionInput
    ) -> HandoffView:
        context = authority(request, None, "conversation.write")
        return bound(request).decide_handoff(context, handoff_id, body, accept=True)

    @router.post(
        "/handoffs/{handoff_id}/return",
        response_model=HandoffView,
        operation_id="returnConversationHandoff",
    )
    def return_handoff(
        request: Request, handoff_id: UUID, body: HandoffActionInput
    ) -> HandoffView:
        context = authority(request, None, "conversation.write")
        return bound(request).decide_handoff(context, handoff_id, body, accept=False)

    @router.post(
        "/handoffs/{handoff_id}/complete",
        response_model=HandoffView,
        operation_id="completeConversationHandoff",
    )
    def complete_handoff(
        request: Request, handoff_id: UUID, body: HandoffActionInput
    ) -> HandoffView:
        context = authority(request, None, "conversation.write")
        return bound(request).complete_handoff(context, handoff_id, body)

    @router.get("/sources", response_model=SourcePage, operation_id="listConversationSources")
    def list_sources(request: Request) -> SourcePage:
        context = authority(request, None, "conversation.read")
        return bound(request).list_sources(context)

    @router.get("/search", response_model=SearchPage, operation_id="searchConversation")
    def search(
        request: Request,
        q: Annotated[str, Query(min_length=1, max_length=200)],
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> SearchPage:
        context = authority(request, None, "conversation.read")
        return bound(request).search(context, q, limit)

    @router.get(
        "/summary",
        response_model=ConversationSummary,
        operation_id="getConversationSummary",
    )
    def summary(request: Request) -> ConversationSummary:
        context = authority(request, None, "conversation.read")
        return bound(request).summary(context)

    application.include_router(router)

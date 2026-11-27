from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.fulfillment.authority import (
    AuthorityFailure,
    RunStateReader,
    SubmissionAuthority,
)
from senly.fulfillment.models import (
    AcceptanceCreateInput,
    BusinessAcceptanceView,
    BusinessObjectPage,
    DifferenceCreateInput,
    DuplicateCheckView,
    ExecutionRecordView,
    FulfillmentCreateInput,
    FulfillmentPage,
    FulfillmentView,
    PartialCompletionPage,
    ReceiptCreateInput,
    ReceiptEvidenceView,
    RecoveryRecordInput,
    SourceEventInput,
    SubmissionCreateInput,
    SubmissionQueryInput,
    SubmissionState,
    SubmissionView,
)
from senly.fulfillment.service import Fulfillment, FulfillmentFailure
from senly.fulfillment.source import SourceSystem
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]
type SubmitForRun = Callable[
    [Fulfillment, Request, TrustedExecutionContext, SubmissionCreateInput, str], SubmissionView
]
type OnSubmissionAccepted = Callable[[TrustedExecutionContext, SubmissionView], None]
type OnFulfillmentUpdated = Callable[[TrustedExecutionContext, FulfillmentView], None]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]
ExpectedVersion = Annotated[str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')]


def install_fulfillment(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authority: SubmissionAuthority,
    source: SourceSystem,
    authorize: Authorize,
    submit_for_run: SubmitForRun | None = None,
    run_states: RunStateReader | None = None,
    display_name: Callable[[AuthenticatedIdentity], str] | None = None,
    principal_name: Callable[[UUID], str | None] | None = None,
    on_submission_accepted: OnSubmissionAccepted | None = None,
    on_fulfillment_updated: OnFulfillmentUpdated | None = None,
    ensure_tables: bool = False,
) -> Fulfillment:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("fulfillment 需要 SQLAlchemy Engine")
    if ensure_tables:
        from senly.fulfillment import store

        store.ensure_schema(engine)
    service = Fulfillment(
        engine,
        audit,
        policies,
        authority=authority,
        source=source,
        run_states=run_states,
        principal_name=principal_name,
    )

    router = APIRouter()

    @application.exception_handler(FulfillmentFailure)
    async def fulfillment_failure(
        request: Request, error: FulfillmentFailure
    ) -> JSONResponse:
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

    @application.exception_handler(AuthorityFailure)
    async def authority_failure(
        request: Request, error: AuthorityFailure
    ) -> JSONResponse:
        action = (
            RecoveryAction.REAUTHENTICATE
            if error.status_code == 403
            else RecoveryAction.READ_CURRENT
        )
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
            raise FulfillmentFailure(403, "FULFILLMENT_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    def etag(response: Response, version: str) -> None:
        response.headers["ETag"] = '"' + version + '"'

    @router.get(
        "/api/v1/fulfillment/submissions",
        response_model=SubmissionView,
        operation_id="preflightBusinessSubmission",
        openapi_extra={"x-permission": "fulfillment.submission.read"},
    )
    def preflight(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        case_number: Annotated[str, Query(min_length=1, max_length=32)],
    ) -> SubmissionView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            COLLECTION_RESOURCE,
            "fulfillment.submission.read",
        )
        return service.preflight(context, case_number)

    @router.post(
        "/api/v1/fulfillment/submissions",
        response_model=SubmissionView,
        status_code=201,
        operation_id="submitBusinessDocument",
        openapi_extra={"x-permission": "fulfillment.submission.submit"},
    )
    def create_submission(
        body: SubmissionCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SubmissionView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            COLLECTION_RESOURCE,
            "fulfillment.submission.submit",
        )
        view = (
            submit_for_run(service, request, context, body, key)
            if body.run_ref is not None and submit_for_run is not None
            else service.create_submission(context, body, key, body.run_ref)
        )
        if view.state is SubmissionState.ACCEPTED and on_submission_accepted is not None:
            on_submission_accepted(context, view)
        if view.version != "0":
            etag(response, view.version)
        return view

    @router.get(
        "/api/v1/fulfillment/submissions/{request_id}",
        response_model=SubmissionView,
        operation_id="getBusinessSubmission",
        openapi_extra={"x-permission": "fulfillment.submission.read"},
    )
    def get_submission(
        request_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> SubmissionView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            request_id,
            "fulfillment.submission.read",
        )
        return service.get_submission(context, request_id)

    @router.post(
        "/api/v1/fulfillment/submissions/{request_id}/query",
        response_model=SubmissionView,
        operation_id="queryBusinessDocument",
        openapi_extra={"x-permission": "fulfillment.submission.query"},
    )
    def query_submission(
        request_id: UUID,
        body: SubmissionQueryInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SubmissionView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            request_id,
            "fulfillment.submission.query",
        )
        view = service.query_submission(context, request_id, body, key)
        if view.state is SubmissionState.ACCEPTED and on_submission_accepted is not None:
            on_submission_accepted(context, view)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/fulfillment/submissions/{request_id}/execution",
        response_model=ExecutionRecordView,
        operation_id="getBusinessDocumentExecution",
        openapi_extra={"x-permission": "fulfillment.submission.read"},
    )
    def execution(
        request_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ExecutionRecordView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            request_id,
            "fulfillment.submission.read",
        )
        return service.execution(context, request_id)

    @router.get(
        "/api/v1/fulfillment/submissions/{request_id}/evidence",
        response_model=ReceiptEvidenceView,
        operation_id="getBusinessDocumentEvidence",
        openapi_extra={"x-permission": "fulfillment.submission.read"},
    )
    def evidence(
        request_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ReceiptEvidenceView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            request_id,
            "fulfillment.submission.read",
        )
        return service.evidence(context, request_id)

    @router.get(
        "/api/v1/fulfillment/business-objects",
        response_model=BusinessObjectPage,
        operation_id="listBusinessObjects",
        openapi_extra={"x-permission": "fulfillment.duplicate.read"},
    )
    def list_business_objects(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query(max_length=24)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 8,
    ) -> BusinessObjectPage:
        _, context = context_for(
            request,
            credentials,
            cookie,
            COLLECTION_RESOURCE,
            "fulfillment.duplicate.read",
        )
        return service.list_business_objects(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.get(
        "/api/v1/fulfillment/duplicate-checks/{request_id}",
        response_model=DuplicateCheckView,
        operation_id="getDuplicateRequestCheck",
        openapi_extra={"x-permission": "fulfillment.duplicate.read"},
    )
    def duplicate_check(
        request_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> DuplicateCheckView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            request_id,
            "fulfillment.duplicate.read",
        )
        return service.duplicate_check(context, request_id)

    @router.post(
        "/api/v1/fulfillment/duplicate-checks/{request_id}/records",
        response_model=DuplicateCheckView,
        status_code=201,
        operation_id="recordDuplicateRequestCheck",
        openapi_extra={"x-permission": "fulfillment.duplicate.check"},
    )
    def record_duplicate_check(
        request_id: UUID,
        body: RecoveryRecordInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> DuplicateCheckView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            request_id,
            "fulfillment.duplicate.check",
        )
        view = service.record_duplicate_check(context, request_id, body, key)
        etag(response, view.request.version)
        return view

    @router.get(
        "/api/v1/fulfillment/business-acceptances",
        response_model=BusinessAcceptanceView,
        operation_id="getBusinessAcceptance",
        openapi_extra={"x-permission": "fulfillment.acceptance.read"},
    )
    def business_acceptance(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        run_ref: Annotated[str, Query(min_length=1, max_length=64)],
    ) -> BusinessAcceptanceView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            COLLECTION_RESOURCE,
            "fulfillment.acceptance.read",
        )
        return service.business_acceptance(context, run_ref)

    @router.post(
        "/api/v1/fulfillment/business-acceptances",
        response_model=BusinessAcceptanceView,
        status_code=201,
        operation_id="confirmBusinessAcceptance",
        openapi_extra={"x-permission": "fulfillment.acceptance.confirm"},
    )
    def confirm_acceptance(
        body: AcceptanceCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> BusinessAcceptanceView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            COLLECTION_RESOURCE,
            "fulfillment.acceptance.confirm",
        )
        return service.confirm_acceptance(context, body, key)

    @router.get(
        "/api/v1/fulfillment/fulfillments",
        response_model=FulfillmentPage,
        operation_id="listFulfillments",
        openapi_extra={"x-permission": "fulfillment.record.read"},
    )
    def list_fulfillments(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query(max_length=24)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 8,
    ) -> FulfillmentPage:
        _, context = context_for(
            request,
            credentials,
            cookie,
            COLLECTION_RESOURCE,
            "fulfillment.record.read",
        )
        return service.list_fulfillments(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.get(
        "/api/v1/fulfillment/fulfillments/{fulfillment_id}",
        response_model=FulfillmentView,
        operation_id="getFulfillment",
        openapi_extra={"x-permission": "fulfillment.record.read"},
    )
    def get_fulfillment(
        fulfillment_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> FulfillmentView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            fulfillment_id,
            "fulfillment.record.read",
        )
        return service.get_fulfillment(context, fulfillment_id)

    @router.post(
        "/api/v1/fulfillment/fulfillments",
        response_model=FulfillmentView,
        status_code=201,
        operation_id="registerFulfillment",
        openapi_extra={"x-permission": "fulfillment.record.create"},
    )
    def create_fulfillment(
        body: FulfillmentCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FulfillmentView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            COLLECTION_RESOURCE,
            "fulfillment.record.create",
        )
        view = service.create_fulfillment(context, body, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/fulfillment/fulfillments/{fulfillment_id}/events",
        response_model=FulfillmentView,
        operation_id="ingestFulfillmentEvent",
        openapi_extra={"x-permission": "fulfillment.record.ingest"},
    )
    def ingest_event(
        fulfillment_id: UUID,
        body: SourceEventInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FulfillmentView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            fulfillment_id,
            "fulfillment.record.ingest",
        )
        view = service.ingest_event(context, fulfillment_id, body, key)
        if on_fulfillment_updated is not None:
            on_fulfillment_updated(context, view)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/fulfillment/fulfillments/{fulfillment_id}/receipts",
        response_model=FulfillmentView,
        status_code=201,
        operation_id="registerFulfillmentReceipt",
        openapi_extra={"x-permission": "fulfillment.record.receive"},
    )
    def receive(
        fulfillment_id: UUID,
        body: ReceiptCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FulfillmentView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            fulfillment_id,
            "fulfillment.record.receive",
        )
        view = service.receive(context, fulfillment_id, body, key)
        if on_fulfillment_updated is not None:
            on_fulfillment_updated(context, view)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/fulfillment/fulfillments/{fulfillment_id}/differences",
        response_model=FulfillmentView,
        status_code=201,
        operation_id="createFulfillmentDifference",
        openapi_extra={"x-permission": "fulfillment.difference.create"},
    )
    def create_difference(
        fulfillment_id: UUID,
        body: DifferenceCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FulfillmentView:
        _, context = context_for(
            request,
            credentials,
            cookie,
            fulfillment_id,
            "fulfillment.difference.create",
        )
        view = service.create_difference(context, fulfillment_id, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/fulfillment/partial-completions",
        response_model=PartialCompletionPage,
        operation_id="listPartialCompletions",
        openapi_extra={"x-permission": "fulfillment.partial.read"},
    )
    def partial_completions(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query(max_length=24)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 8,
    ) -> PartialCompletionPage:
        _, context = context_for(
            request,
            credentials,
            cookie,
            COLLECTION_RESOURCE,
            "fulfillment.partial.read",
        )
        return service.partial_completion(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.post(
        "/api/v1/fulfillment/partial-completions/{fulfillment_id}/records",
        response_model=PartialCompletionPage,
        status_code=201,
        operation_id="recordPartialCompletion",
        openapi_extra={"x-permission": "fulfillment.partial.record"},
    )
    def record_partial_completion(
        fulfillment_id: UUID,
        body: RecoveryRecordInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> PartialCompletionPage:
        _, context = context_for(
            request,
            credentials,
            cookie,
            fulfillment_id,
            "fulfillment.partial.record",
        )
        return service.record_partial_completion(context, fulfillment_id, body, key)

    application.include_router(router)
    return service

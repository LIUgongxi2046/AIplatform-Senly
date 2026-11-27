from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from senly.adoption import store
from senly.adoption.models import (
    AdoptionFailure,
    ExpansionReviewInput,
    ExpansionReviewPage,
    ExpansionReviewView,
    RetentionPolicySource,
)
from senly.adoption.service import AdoptionHandoverReader, AdoptionService
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.value_models import (
    Adoption,
    AdoptionCohortDefinition,
    AdoptionPage,
    AdoptionTaskInput,
    AdoptionTaskPage,
    AdoptionView,
    SupportDefinition,
    SupportItemPage,
    SupportItemView,
    SupportRecordInput,
    SupportVerifyInput,
    ValueCheckInput,
    ValueRecordDefinition,
    ValueRecordPage,
    ValueRecordView,
)
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]


def install_adoption(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    display_name: Callable[[AuthenticatedIdentity], str] | None = None,
    ensure_tables: bool = False,
    handover_reader: AdoptionHandoverReader | None = None,
) -> None:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("adoption 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    del display_name
    service = AdoptionService(engine, audit, policies, handover_reader=handover_reader)
    router = APIRouter()

    @application.exception_handler(AdoptionFailure)
    async def adoption_failure(
        request: Request, error: AdoptionFailure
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
            raise AdoptionFailure(403, "ADOPTION_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    def etag(response: Response, version: str) -> None:
        response.headers["ETag"] = '"' + version + '"'

    # ── adoption ─────────────────────────────────────────────────────

    @router.get(
        "/api/v1/adoption",
        response_model=AdoptionPage,
        operation_id="listAdoption",
        openapi_extra={"x-permission": "adoption.read"},
    )
    def list_adoption(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        search: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> AdoptionPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "adoption.read"
        )
        items = service.list_cohorts(
            context,
            search=search,
            offset=0 if cursor is None else int(cursor),
            limit=limit,
        )
        return AdoptionPage(
            items=items,
            next_cursor=str(0 if cursor is None else int(cursor) + limit)
            if len(items) == limit
            else None,
            as_of=datetime.now(UTC),
        )

    @router.post(
        "/api/v1/adoption",
        response_model=AdoptionView,
        status_code=201,
        operation_id="createAdoption",
        openapi_extra={"x-permission": "adoption.manage"},
    )
    def create_adoption(
        body: AdoptionCohortDefinition,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> AdoptionView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "adoption.manage"
        )
        view = service.create_cohort(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/adoption/{cohort_id}",
        response_model=AdoptionView,
        operation_id="getAdoption",
        openapi_extra={"x-permission": "adoption.read"},
    )
    def get_adoption(
        cohort_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> AdoptionView:
        _, context = context_for(
            request, credentials, cookie, cohort_id, "adoption.read"
        )
        return service.get_cohort(context, cohort_id)

    @router.post(
        "/api/v1/adoption/{cohort_id}/record",
        response_model=AdoptionView,
        status_code=201,
        operation_id="recordAdoptionTask",
        openapi_extra={"x-permission": "adoption.record"},
    )
    def record_adoption_task(
        cohort_id: UUID,
        body: AdoptionTaskInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> AdoptionView:
        _, context = context_for(
            request, credentials, cookie, cohort_id, "adoption.record"
        )
        view = service.record_task(context, cohort_id, body, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/adoption/{cohort_id}/verify",
        response_model=AdoptionView,
        operation_id="verifyAdoption",
        openapi_extra={"x-permission": "adoption.verify"},
    )
    def verify_adoption(
        cohort_id: UUID,
        body: ValueCheckInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> AdoptionView:
        _, context = context_for(
            request, credentials, cookie, cohort_id, "adoption.verify"
        )
        view = service.verify_cohort(context, cohort_id, body, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/adoption/{cohort_id}/confirm",
        response_model=AdoptionView,
        operation_id="confirmAdoption",
        openapi_extra={"x-permission": "adoption.confirm"},
    )
    def confirm_adoption(
        cohort_id: UUID,
        body: ValueCheckInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> AdoptionView:
        _, context = context_for(
            request, credentials, cookie, cohort_id, "adoption.confirm"
        )
        view = service.confirm_cohort(context, cohort_id, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/adoption/{cohort_id}/tasks",
        response_model=AdoptionTaskPage,
        operation_id="listAdoptionTasks",
        openapi_extra={"x-permission": "adoption.read_tasks"},
    )
    def list_adoption_tasks(
        cohort_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        entered_ai: bool | None = None,
        eligible: bool | None = None,
        adoption: Adoption | None = None,
        business_complete: bool | None = None,
        quality_accepted: bool | None = None,
        search: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> AdoptionTaskPage:
        _, context = context_for(
            request, credentials, cookie, cohort_id, "adoption.read_tasks"
        )
        return service.list_tasks(
            context,
            cohort_id,
            entered_ai=entered_ai,
            eligible=eligible,
            adoption=adoption,
            business_complete=business_complete,
            quality_accepted=quality_accepted,
            search=search,
            offset=0 if cursor is None else int(cursor),
            limit=limit,
        )

    # ── value-records ────────────────────────────────────────────────

    @router.get(
        "/api/v1/value-records",
        response_model=ValueRecordPage,
        operation_id="listValueRecords",
        openapi_extra={"x-permission": "value_record.read"},
    )
    def list_value_records(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        task_cohort_id: UUID | None = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ValueRecordPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "value_record.read"
        )
        return service.list_value_records(
            context,
            task_cohort_id=task_cohort_id,
            offset=0 if cursor is None else int(cursor),
            limit=limit,
        )

    @router.post(
        "/api/v1/value-records",
        response_model=ValueRecordView,
        status_code=201,
        operation_id="createValueRecord",
        openapi_extra={"x-permission": "value_record.record"},
    )
    def create_value_record(
        body: ValueRecordDefinition,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ValueRecordView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "value_record.record"
        )
        view = service.create_value_record(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/value-records/{record_id}",
        response_model=ValueRecordView,
        operation_id="getValueRecord",
        openapi_extra={"x-permission": "value_record.read"},
    )
    def get_value_record(
        record_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ValueRecordView:
        _, context = context_for(
            request, credentials, cookie, record_id, "value_record.read"
        )
        return service.get_value_record(context, record_id)

    @router.post(
        "/api/v1/value-records/{record_id}/verify",
        response_model=ValueRecordView,
        operation_id="verifyValueRecord",
        openapi_extra={"x-permission": "value_record.verify"},
    )
    def verify_value_record(
        record_id: UUID,
        body: ValueCheckInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ValueRecordView:
        _, context = context_for(
            request, credentials, cookie, record_id, "value_record.verify"
        )
        view = service.verify_value_record(context, record_id, body, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/value-records/{record_id}/confirm",
        response_model=ValueRecordView,
        operation_id="confirmValueRecord",
        openapi_extra={"x-permission": "value_record.finance_confirm"},
    )
    def confirm_value_record(
        record_id: UUID,
        body: ValueCheckInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ValueRecordView:
        _, context = context_for(
            request, credentials, cookie, record_id, "value_record.finance_confirm"
        )
        view = service.confirm_value_record(context, record_id, body, key)
        etag(response, view.version)
        return view

    # ── support-items ────────────────────────────────────────────────

    @router.get(
        "/api/v1/support-items",
        response_model=SupportItemPage,
        operation_id="listSupportItems",
        openapi_extra={"x-permission": "support_item.read"},
    )
    def list_support_items(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        run_id: UUID | None = None,
        device_id: UUID | None = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> SupportItemPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "support_item.read"
        )
        return service.list_support_items(
            context,
            run_id=run_id,
            device_id=device_id,
            offset=0 if cursor is None else int(cursor),
            limit=limit,
        )

    @router.post(
        "/api/v1/support-items",
        response_model=SupportItemView,
        status_code=200,
        operation_id="createSupportItem",
        openapi_extra={"x-permission": "support_item.record"},
    )
    def create_support_item(
        body: SupportDefinition,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SupportItemView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "support_item.record"
        )
        view = service.create_support_item(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/support-items/{item_id}",
        response_model=SupportItemView,
        operation_id="getSupportItem",
        openapi_extra={"x-permission": "support_item.read"},
    )
    def get_support_item(
        item_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> SupportItemView:
        _, context = context_for(
            request, credentials, cookie, item_id, "support_item.read"
        )
        return service.get_support_item(context, item_id)

    @router.post(
        "/api/v1/support-items/{item_id}/record",
        response_model=SupportItemView,
        status_code=200,
        operation_id="recordSupportItem",
        openapi_extra={"x-permission": "support_item.record"},
    )
    def record_support_item(
        item_id: UUID,
        body: SupportRecordInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SupportItemView:
        _, context = context_for(
            request, credentials, cookie, item_id, "support_item.record"
        )
        view = service.record_support_item(context, item_id, body, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/support-items/{item_id}/verify",
        response_model=SupportItemView,
        operation_id="verifySupportItem",
        openapi_extra={"x-permission": "support_item.verify"},
    )
    def verify_support_item(
        item_id: UUID,
        body: SupportVerifyInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SupportItemView:
        _, context = context_for(
            request, credentials, cookie, item_id, "support_item.verify"
        )
        view = service.verify_support_item(context, item_id, body, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/support-items/{item_id}/confirm",
        response_model=SupportItemView,
        operation_id="confirmSupportItem",
        openapi_extra={"x-permission": "support_item.confirm"},
    )
    def confirm_support_item(
        item_id: UUID,
        body: ValueCheckInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SupportItemView:
        _, context = context_for(
            request, credentials, cookie, item_id, "support_item.confirm"
        )
        view = service.confirm_support_item(context, item_id, body, key)
        etag(response, view.version)
        return view

    # ── expansion-reviews ────────────────────────────────────────────

    @router.get(
        "/api/v1/expansion-reviews",
        response_model=ExpansionReviewPage,
        operation_id="listExpansionReviews",
        openapi_extra={"x-permission": "expansion_review.read"},
    )
    def list_expansion_reviews(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ExpansionReviewPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "expansion_review.read"
        )
        return service.list_expansion_reviews(
            context, offset=0 if cursor is None else int(cursor), limit=limit
        )

    @router.post(
        "/api/v1/expansion-reviews",
        response_model=ExpansionReviewView,
        status_code=201,
        operation_id="createExpansionReview",
        openapi_extra={"x-permission": "expansion_review.manage"},
    )
    def create_expansion_review(
        body: ExpansionReviewInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ExpansionReviewView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "expansion_review.manage"
        )
        view = service.create_expansion_review(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/expansion-reviews/{review_id}",
        response_model=ExpansionReviewView,
        operation_id="getExpansionReview",
        openapi_extra={"x-permission": "expansion_review.read"},
    )
    def get_expansion_review(
        review_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ExpansionReviewView:
        _, context = context_for(
            request, credentials, cookie, review_id, "expansion_review.read"
        )
        return service.get_expansion_review(context, review_id)

    application.include_router(router)

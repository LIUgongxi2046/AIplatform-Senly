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
from senly.membership import store
from senly.membership.models import (
    CampaignContentInput,
    CampaignCopyDraftView,
    CampaignCreateInput,
    CampaignGenerateCopyInput,
    CampaignPage,
    CampaignReviewInput,
    CampaignSegmentInput,
    CampaignView,
    ConsentRevokeInput,
    MemberConsentView,
    MembershipFailureCode,
    OutreachCreateInput,
    OutreachView,
)
from senly.membership.service import CopyGenerator, MembershipFailure, MembershipService

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]


def install_membership(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    principal_name: Callable[[UUID], str | None] | None = None,
    copy_generator: CopyGenerator | None = None,
    ensure_tables: bool = False,
) -> MembershipService:
    if not isinstance(engine, Engine):
        raise TypeError("membership 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = MembershipService(
        engine,
        audit,
        policies,
        principal_name=principal_name,
        copy_generator=copy_generator,
    )
    router = APIRouter()

    @application.exception_handler(MembershipFailure)
    async def membership_failure(request: Request, error: MembershipFailure) -> JSONResponse:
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
            raise MembershipFailure(
                403, MembershipFailureCode.DENIED.value, "当前请求超出授权动作"
            )
        return authenticated, context

    @router.get(
        "/api/v1/membership/campaigns",
        response_model=CampaignPage,
        operation_id="listMembershipCampaigns",
        openapi_extra={"x-permission": "membership.campaign.read"},
    )
    def list_campaigns(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query(max_length=32)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> CampaignPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "membership.campaign.read"
        )
        return service.list_campaigns(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.post(
        "/api/v1/membership/campaigns",
        response_model=CampaignView,
        status_code=201,
        operation_id="createMembershipCampaign",
        openapi_extra={"x-permission": "membership.campaign.write"},
    )
    def create_campaign(
        body: CampaignCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> CampaignView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "membership.campaign.write"
        )
        return service.create_campaign(context, body, key)

    @router.get(
        "/api/v1/membership/campaigns/{campaign_id}",
        response_model=CampaignView,
        operation_id="getMembershipCampaign",
        openapi_extra={"x-permission": "membership.campaign.read"},
    )
    def get_campaign(
        campaign_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> CampaignView:
        _, context = context_for(
            request, credentials, cookie, campaign_id, "membership.campaign.read"
        )
        return service.get_campaign(context, str(campaign_id))

    @router.post(
        "/api/v1/membership/campaigns/{campaign_id}/segment",
        response_model=CampaignView,
        operation_id="calculateMembershipSegment",
        openapi_extra={"x-permission": "membership.campaign.write"},
    )
    def calculate_segment(
        campaign_id: UUID,
        body: CampaignSegmentInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> CampaignView:
        _, context = context_for(
            request, credentials, cookie, campaign_id, "membership.campaign.write"
        )
        return service.calculate_segment(context, str(campaign_id), body, key)

    @router.post(
        "/api/v1/membership/campaigns/{campaign_id}/content",
        response_model=CampaignView,
        operation_id="saveMembershipContent",
        openapi_extra={"x-permission": "membership.campaign.write"},
    )
    def save_content(
        campaign_id: UUID,
        body: CampaignContentInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> CampaignView:
        _, context = context_for(
            request, credentials, cookie, campaign_id, "membership.campaign.write"
        )
        return service.save_content(context, str(campaign_id), body, key)

    @router.post(
        "/api/v1/membership/campaigns/{campaign_id}/generate-copy",
        response_model=CampaignCopyDraftView,
        operation_id="generateMembershipCopy",
        openapi_extra={"x-permission": "membership.campaign.write"},
    )
    def generate_copy(
        campaign_id: UUID,
        body: CampaignGenerateCopyInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> CampaignCopyDraftView:
        _, context = context_for(
            request, credentials, cookie, campaign_id, "membership.campaign.write"
        )
        return service.generate_copy(context, str(campaign_id), body)

    @router.post(
        "/api/v1/membership/campaigns/{campaign_id}/review",
        response_model=CampaignView,
        operation_id="reviewMembershipCampaign",
        openapi_extra={"x-permission": "membership.campaign.review"},
    )
    def review_campaign(
        campaign_id: UUID,
        body: CampaignReviewInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> CampaignView:
        _, context = context_for(
            request, credentials, cookie, campaign_id, "membership.campaign.review"
        )
        return service.review_campaign(context, str(campaign_id), body, key)

    @router.post(
        "/api/v1/membership/campaigns/{campaign_id}/outreach",
        response_model=OutreachView,
        status_code=201,
        operation_id="createMembershipOutreach",
        openapi_extra={"x-permission": "membership.outreach.create"},
    )
    def create_outreach(
        campaign_id: UUID,
        body: OutreachCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> OutreachView:
        _, context = context_for(
            request, credentials, cookie, campaign_id, "membership.outreach.create"
        )
        return service.create_outreach(context, str(campaign_id), body, key)

    @router.get(
        "/api/v1/membership/outreach/{request_id}",
        response_model=OutreachView,
        operation_id="getMembershipOutreach",
        openapi_extra={"x-permission": "membership.outreach.read"},
    )
    def get_outreach(
        request_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> OutreachView:
        _, context = context_for(
            request, credentials, cookie, request_id, "membership.outreach.read"
        )
        return service.get_outreach(context, str(request_id))

    @router.post(
        "/api/v1/membership/outreach/{request_id}/query-receipt",
        response_model=OutreachView,
        operation_id="queryMembershipOutreachReceipt",
        openapi_extra={"x-permission": "membership.outreach.read"},
    )
    def query_outreach_receipt(
        request_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> OutreachView:
        _, context = context_for(
            request, credentials, cookie, request_id, "membership.outreach.read"
        )
        return service.query_outreach_receipt(context, str(request_id), key)

    @router.post(
        "/api/v1/membership/consents/{member_id}/revoke",
        response_model=MemberConsentView,
        operation_id="revokeMembershipConsent",
        openapi_extra={"x-permission": "membership.consent.write"},
    )
    def revoke_consent(
        member_id: str,
        body: ConsentRevokeInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> MemberConsentView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "membership.consent.write"
        )
        return service.revoke_consent(context, member_id, body, key)

    application.include_router(router)
    return service

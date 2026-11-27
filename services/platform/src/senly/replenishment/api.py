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
from senly.replenishment import store
from senly.replenishment.models import (
    ForecastProfileView,
    PlanAdoptInput,
    PlanConfirmInput,
    PlanCreateInput,
    PlanPage,
    PlanView,
    ReplenishmentFailureCode,
    SnapshotRefreshInput,
)
from senly.replenishment.service import (
    OnPlanAdopted,
    PlanAdvisor,
    ReadPlanFulfillment,
    ReplenishmentFailure,
    ReplenishmentService,
)

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]


def install_replenishment(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    plan_advisor: PlanAdvisor | None = None,
    on_plan_adopted: OnPlanAdopted | None = None,
    read_plan_fulfillment: ReadPlanFulfillment | None = None,
    ensure_tables: bool = False,
) -> ReplenishmentService:
    if not isinstance(engine, Engine):
        raise TypeError("replenishment 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = ReplenishmentService(
        engine,
        audit,
        policies,
        plan_advisor=plan_advisor,
        on_plan_adopted=on_plan_adopted,
        read_plan_fulfillment=read_plan_fulfillment,
    )
    router = APIRouter()

    @application.exception_handler(ReplenishmentFailure)
    async def replenishment_failure(
        request: Request, error: ReplenishmentFailure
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
            raise ReplenishmentFailure(
                403, ReplenishmentFailureCode.DENIED.value, "当前请求超出授权动作"
            )
        return authenticated, context

    @router.get(
        "/api/v1/replenishment/forecast-profile",
        response_model=ForecastProfileView,
        operation_id="getForecastProfile",
        openapi_extra={"x-permission": "replenishment.plan.read"},
    )
    def get_forecast_profile(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ForecastProfileView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "replenishment.plan.read"
        )
        return service.get_forecast_profile(context)

    @router.post(
        "/api/v1/forecast/invoke",
        operation_id="invokeInactiveForecastService",
        openapi_extra={"x-permission": "replenishment.plan.read"},
    )
    def invoke_forecast(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> None:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "replenishment.plan.read"
        )
        service.reject_inactive_forecast(context)

    @router.get(
        "/api/v1/replenishment/plans",
        response_model=PlanPage,
        operation_id="listReplenishmentPlans",
        openapi_extra={"x-permission": "replenishment.plan.read"},
    )
    def list_plans(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query(max_length=24)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> PlanPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "replenishment.plan.read"
        )
        return service.list_plans(context, status=status, query=query, cursor=cursor, limit=limit)

    @router.post(
        "/api/v1/replenishment/plans",
        response_model=PlanView,
        status_code=201,
        operation_id="createReplenishmentPlan",
        openapi_extra={"x-permission": "replenishment.plan.write"},
    )
    def create_plan(
        body: PlanCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> PlanView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "replenishment.plan.write"
        )
        return service.create_plan(context, body, key)

    @router.get(
        "/api/v1/replenishment/plans/{plan_id}",
        response_model=PlanView,
        operation_id="getReplenishmentPlan",
        openapi_extra={"x-permission": "replenishment.plan.read"},
    )
    def get_plan(
        plan_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> PlanView:
        _, context = context_for(
            request, credentials, cookie, plan_id, "replenishment.plan.read"
        )
        return service.get_plan(context, str(plan_id))

    @router.patch(
        "/api/v1/replenishment/plans/{plan_id}",
        response_model=PlanView,
        operation_id="confirmReplenishmentPlan",
        openapi_extra={"x-permission": "replenishment.plan.write"},
    )
    def confirm_plan(
        plan_id: UUID,
        body: PlanConfirmInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> PlanView:
        _, context = context_for(
            request, credentials, cookie, plan_id, "replenishment.plan.write"
        )
        return service.confirm_plan(context, str(plan_id), body, key)

    @router.post(
        "/api/v1/replenishment/plans/{plan_id}/refresh-snapshot",
        response_model=PlanView,
        operation_id="refreshReplenishmentSnapshot",
        openapi_extra={"x-permission": "replenishment.plan.write"},
    )
    def refresh_snapshot(
        plan_id: UUID,
        body: SnapshotRefreshInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> PlanView:
        _, context = context_for(
            request, credentials, cookie, plan_id, "replenishment.plan.write"
        )
        return service.refresh_snapshot(context, str(plan_id), body, key)

    @router.post(
        "/api/v1/replenishment/plans/{plan_id}/adopt",
        response_model=PlanView,
        operation_id="adoptReplenishmentPlan",
        openapi_extra={"x-permission": "replenishment.plan.adopt"},
    )
    def adopt_plan(
        plan_id: UUID,
        body: PlanAdoptInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> PlanView:
        _, context = context_for(
            request, credentials, cookie, plan_id, "replenishment.plan.adopt"
        )
        return service.adopt_plan(context, str(plan_id), body, key)

    application.include_router(router)
    return service

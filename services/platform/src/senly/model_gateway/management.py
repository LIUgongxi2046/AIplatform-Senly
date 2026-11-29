from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Protocol, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import (
    CapabilityEnableInput,
    CapabilityVerificationResult,
    ModelDisableInput,
    ModelVerificationInput,
    ModelVerificationReviewInput,
    ModelVerificationReviewView,
    ModelView,
)
from senly.contracts.governance_models import AuditEventView, EvidenceRef, IntegrityState, Outcome
from senly.contracts.metering_models import (
    BudgetAdjustmentInput,
    BudgetAdjustmentPage,
    BudgetAdjustmentView,
    BudgetApprovalInput,
    BudgetScopeInput,
    BudgetScopePage,
    BudgetScopeView,
    ModelCallPage,
    ModelCallView,
)
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.identity.authorization import trusted_request_identity
from senly.identity.models import TrustedExecutionContext
from senly.identity.service import IdentityService
from senly.metering.approval import BudgetApprovalService
from senly.metering.queries import MeteringQueries, ModelUsageSummary, UsageSummary
from senly.model_gateway.access import ModelAccessDefinition, ModelAccessRecord, ModelAccessService
from senly.model_gateway.credential import (
    CredentialRotationDefinition,
    CredentialRotationRecord,
    CredentialRotationService,
)
from senly.model_gateway.errors import ModelInputError, ModelVersionRequired
from senly.model_gateway.export_authority import ExportAuthentication
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.verification_review import ModelVerificationReviewService


class AccessDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    decision: Annotated[str, Field(pattern="^(APPROVE|REJECT)$")]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class AccessRevokeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class RotationRequestInput(CredentialRotationDefinition):
    expected_model_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class RotationVerifyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    result: Annotated[str, Field(pattern="^(Passed|Failed)$")]
    verification_ref: UUID


class RotationRecoverInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class ModelAccessPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ModelAccessRecord]
    next_cursor: None = None
    as_of: AwareDatetime


class CredentialRotationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[CredentialRotationRecord]
    next_cursor: None = None
    as_of: AwareDatetime


class VerificationStart(Protocol):
    def __call__(
        self,
        context: TrustedExecutionContext,
        authentication: ExportAuthentication,
        request: ModelVerificationInput,
        expected_version: str,
        key: str,
    ) -> ModelView: ...


def _error(request: Request, code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(
        ErrorEnvelope(
            code=code,
            request_id=getattr(request.state, "request_id", uuid4()),
            message=message,
            recovery_action=RecoveryAction.READ_CURRENT,
            retryable=False,
            related_refs=[],
        ).model_dump(mode="json"),
        status_code=status,
    )


def _audit_events(
    connection: Connection, context: TrustedExecutionContext, model_id: UUID
) -> list[AuditEventView]:
    connection.execute(
        text(
            "SELECT set_config('senly.environment_id',:environment,true),"
            "set_config('senly.organization_id',:organization,true)"
        ),
        {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        },
    )
    rows = connection.execute(
        text(
            "SELECT * FROM governance.audit_event WHERE environment_id=:environment "
            "AND organization_id=:organization AND (object_ref LIKE :model "
            "OR object_ref LIKE :credential) ORDER BY created_at,sequence"
        ),
        {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "model": f"model:{model_id}%",
            "credential": f"model-credential:{model_id}:%",
        },
    ).mappings()
    events: list[AuditEventView] = []
    for row in rows:
        document: dict[str, Any] = dict(row)
        document.pop("request_hash", None)
        document.pop("object_hash", None)
        for name in ("version", "sequence", "object_version"):
            document[name] = str(document[name])
        document["outcome"] = Outcome(cast(str, document["outcome"]))
        document["integrity_state"] = IntegrityState(cast(str, document["integrity_state"]))
        document["evidence_refs"] = [
            EvidenceRef(cast(str, item)) for item in cast(list[Any], document["evidence_refs"])
        ]
        events.append(AuditEventView.model_validate(document))
    return events


def install_model_management(
    application: FastAPI,
    models: ModelRegistry,
    budgets: BudgetApprovalService,
    queries: MeteringQueries,
    access: ModelAccessService,
    credentials: CredentialRotationService,
    authorize: Any,
    collection_authority: Any,
    *,
    verification_start: VerificationStart | None = None,
    verification_reviews: ModelVerificationReviewService | None = None,
    usage_call_read: Callable[[Request, UUID], ModelCallView] | None = None,
    usage_original_receipt: Callable[[Request, UUID, str, str], ModelCallView] | None = None,
) -> None:
    async def model_input_error(request: Request, error: Exception) -> JSONResponse:
        failure = cast(ModelInputError, error)
        return _error(request, failure.code, str(failure), failure.status_code)

    async def model_permission_error(request: Request, failure: Exception) -> JSONResponse:
        return _error(request, "RESOURCE_DENIED", "当前主体没有所需资源权限", 403)

    async def model_value_error(request: Request, error: Exception) -> JSONResponse:
        return _error(request, "INVALID_MODEL_INPUT", str(error), 422)

    async def model_lookup_error(request: Request, error: Exception) -> JSONResponse:
        return _error(request, "MODEL_UNAVAILABLE", str(error), 404)

    if ModelInputError not in application.exception_handlers:
        application.add_exception_handler(ModelInputError, model_input_error)
    if PermissionError not in application.exception_handlers:
        application.add_exception_handler(PermissionError, model_permission_error)
    if LookupError not in application.exception_handlers:
        application.add_exception_handler(LookupError, model_lookup_error)
    if ValueError not in application.exception_handlers:
        application.add_exception_handler(ValueError, model_value_error)

    router = APIRouter(prefix="/api/v1")

    def expected(request: Request, header: str | None) -> str:
        if header is None:
            raise ModelVersionRequired("模型操作需要当前If-Match版本")
        return header[1:-1]

    def output(response: Response, model: ModelView) -> ModelView:
        response.headers["ETag"] = f'"{model.version}"'
        return model

    @router.get(
        "/models/{id}/verifications",
        response_model=list[CapabilityVerificationResult],
        operation_id="listModelVerifications",
    )
    def list_verifications(id: UUID, request: Request) -> list[CapabilityVerificationResult]:
        return models.verifications(authorize(request, id, "model.read"), id)

    @router.post(
        "/models/{id}/verify",
        response_model=ModelView,
        status_code=202,
        operation_id="verifyModel",
    )
    def verify_model(
        id: UUID,
        request: Request,
        response: Response,
        body: ModelVerificationInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        expected_version: Annotated[str | None, Header(alias="If-Match")] = None,
    ) -> ModelView:
        context = authorize(request, id, "model.verify")
        if verification_start is None:
            raise ModelInputError("模型验证运行尚未配置")
        version = expected(request, expected_version)
        authenticated = trusted_request_identity(request)
        selected = None
        if authenticated.transport == "SESSION":
            selected = (
                cast(IdentityService, request.app.state.identity_service)
                .session_view(authenticated)
                .current_scope
            )
            if selected is None:
                raise PermissionError("模型验证需要当前会话范围")
        result = verification_start(
            context,
            ExportAuthentication(authenticated_identity=authenticated, session_scope=selected),
            body,
            version,
            key,
        )
        return output(response, result)

    @router.get(
        "/models/{id}/verifications/{verification_id}/review",
        response_model=ModelVerificationReviewView,
        operation_id="getModelVerificationReview",
    )
    def read_verification_review(
        id: UUID, verification_id: UUID, request: Request, response: Response
    ) -> ModelVerificationReviewView:
        context = authorize(request, id, "model.read")
        if verification_reviews is None:
            raise ModelInputError("模型验证人工复核尚未配置")
        result = verification_reviews.read(context, verification_id)
        response.headers["ETag"] = f'"{result.version}"'
        return result

    @router.post(
        "/models/{id}/verifications/{verification_id}/review",
        response_model=ModelVerificationReviewView,
        status_code=200,
        operation_id="reviewModelVerification",
    )
    def review_verification(
        id: UUID,
        verification_id: UUID,
        request: Request,
        response: Response,
        body: ModelVerificationReviewInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> ModelVerificationReviewView:
        context = authorize(request, id, "model.verification.review")
        if verification_reviews is None:
            raise ModelInputError("模型验证人工复核尚未配置")
        result = verification_reviews.submit(context, verification_id, body, key)
        response.headers["ETag"] = f'"{result.version}"'
        return result

    @router.post(
        "/models/{id}/verifications",
        response_model=ModelView,
        operation_id="recordModelVerification",
    )
    def record_verification(
        id: UUID,
        request: Request,
        response: Response,
        body: CapabilityVerificationResult,
    ) -> ModelView:
        if body.resource_id != id:
            raise ModelInputError("模型验证结果与当前模型不一致")
        result = models.read_verified_submission(authorize(request, id, "model.verify"), body)
        return output(response, result)

    @router.post(
        "/models/{id}/enable",
        response_model=ModelView,
        operation_id="enableModel",
    )
    def enable_model(
        id: UUID,
        request: Request,
        response: Response,
        body: CapabilityEnableInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        expected_version: Annotated[str | None, Header(alias="If-Match")] = None,
    ) -> ModelView:
        version = expected(request, expected_version)
        return output(
            response,
            models.enable(
                authorize(request, id, "model.enable"),
                id,
                body,
                version,
                key,
            ),
        )

    @router.post(
        "/models/{id}/exit",
        response_model=ModelView,
        operation_id="exitModel",
    )
    def exit_model(
        id: UUID,
        request: Request,
        response: Response,
        body: ModelDisableInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        expected_version: Annotated[str | None, Header(alias="If-Match")] = None,
    ) -> ModelView:
        if body.mode.value != "NORMAL_EXIT":
            raise ModelInputError("模型退出需要正常退出模式")
        version = expected(request, expected_version)
        return output(
            response,
            models.disable(
                authorize(request, id, "model.disable"),
                id,
                body,
                version,
                key,
            ),
        )

    @router.post(
        "/models/{id}/disable",
        response_model=ModelView,
        operation_id="disableModel",
    )
    def disable_model(
        id: UUID,
        request: Request,
        response: Response,
        body: ModelDisableInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        expected_version: Annotated[str | None, Header(alias="If-Match")] = None,
    ) -> ModelView:
        if body.mode.value != "EMERGENCY":
            raise ModelInputError("紧急停用需要紧急停用模式")
        version = expected(request, expected_version)
        return output(
            response,
            models.disable(
                authorize(request, id, "model.disable"),
                id,
                body,
                version,
                key,
            ),
        )

    @router.get(
        "/models/{id}/credential-rotations",
        response_model=CredentialRotationPage,
        operation_id="listCredentialRotations",
    )
    def list_rotations(id: UUID, request: Request) -> CredentialRotationPage:
        context = authorize(request, id, "model.read")
        return CredentialRotationPage(
            items=credentials.list_rotations(context, id), as_of=datetime.now(UTC)
        )

    @router.post(
        "/models/{id}/credential-rotations",
        response_model=CredentialRotationRecord,
        status_code=201,
        operation_id="rotateModelCredential",
    )
    def rotate_credential(
        id: UUID,
        request: Request,
        body: RotationRequestInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> CredentialRotationRecord:
        context = authorize(request, id, "model.update")
        model = models.get(authorize(request, id, "model.read"), id)
        if model.definition.credential_ref != body.credential_ref:
            raise ModelInputError("凭证引用与当前模型配置不一致")
        definition = CredentialRotationDefinition(
            **body.model_dump(exclude={"expected_model_version"})
        )
        return credentials.rotate(
            context,
            definition,
            expected_model_version=body.expected_model_version,
            current_credential_ref=model.definition.credential_ref,
            key=key,
        )

    @router.post(
        "/models/{id}/credential-rotations/{rotation_id}/verify",
        response_model=CredentialRotationRecord,
        operation_id="verifyModelCredential",
    )
    def verify_credential(
        id: UUID,
        rotation_id: UUID,
        request: Request,
        body: RotationVerifyInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> CredentialRotationRecord:
        context = authorize(request, id, "model.update")
        return credentials.verify(
            context,
            rotation_id,
            result=cast(Any, body.result),
            verification_ref=body.verification_ref,
            expected_version=body.expected_version,
            key=key,
        )

    @router.post(
        "/models/{id}/credential-rotations/{rotation_id}/recover",
        response_model=CredentialRotationRecord,
        operation_id="recoverModelCredential",
    )
    def recover_credential(
        id: UUID,
        rotation_id: UUID,
        request: Request,
        body: RotationRecoverInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> CredentialRotationRecord:
        context = authorize(request, id, "model.update")
        return credentials.recover(
            context,
            rotation_id,
            expected_version=body.expected_version,
            key=key,
        )

    @router.get(
        "/models/{id}/history",
        response_model=list[AuditEventView],
        operation_id="listModelHistory",
    )
    def list_history(id: UUID, request: Request) -> list[AuditEventView]:
        context = authorize(request, id, "model.read")
        models.get(context, id)
        with models.engine.begin() as connection:
            return _audit_events(connection, context, id)

    @router.get("/budget-scopes", response_model=BudgetScopePage, operation_id="listBudgetScopes")
    def list_budget_scopes(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> BudgetScopePage:
        context = collection_authority(request, "budget_scope.read")
        return budgets.list_scopes(context, limit=limit)

    @router.post(
        "/budget-scopes",
        response_model=BudgetScopeView,
        status_code=201,
        operation_id="createBudgetScope",
    )
    def create_budget_scope(
        request: Request,
        body: BudgetScopeInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> BudgetScopeView:
        context = collection_authority(request, "budget_scope.create")
        return budgets.create(context, body, key)

    @router.get(
        "/budget-scopes/{id}",
        response_model=BudgetScopeView,
        operation_id="getBudgetScope",
    )
    def get_budget_scope(id: UUID, request: Request) -> BudgetScopeView:
        return budgets.scope(authorize(request, id, "budget_scope.read"), id)

    @router.get(
        "/budget-scopes/{id}/adjustments",
        response_model=BudgetAdjustmentPage,
        operation_id="listBudgetAdjustments",
    )
    def list_budget_adjustments(
        id: UUID,
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> BudgetAdjustmentPage:
        context = authorize(request, id, "budget_scope.read")
        return budgets.list_adjustments(context, scope_id=id, limit=limit)

    @router.post(
        "/budget-scopes/{id}/adjustments",
        response_model=BudgetAdjustmentView,
        status_code=201,
        operation_id="requestBudgetAdjustment",
    )
    def request_budget_adjustment(
        id: UUID,
        request: Request,
        body: BudgetAdjustmentInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> BudgetAdjustmentView:
        return budgets.request_adjustment(
            authorize(request, id, "budget_scope.request"), id, body, key
        )

    @router.get(
        "/budget-adjustments",
        response_model=BudgetAdjustmentPage,
        operation_id="listBudgetDecisions",
    )
    def list_budget_decisions(
        request: Request,
        state: Annotated[
            str | None,
            Query(pattern="^(Pending|Approved|Rejected|Superseded)$"),
        ] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> BudgetAdjustmentPage:
        context = collection_authority(request, "budget_scope.read")
        return budgets.list_adjustments(context, state=state, limit=limit)

    @router.get(
        "/budget-adjustments/{id}",
        response_model=BudgetAdjustmentView,
        operation_id="getBudgetAdjustment",
    )
    def get_budget_adjustment(id: UUID, request: Request) -> BudgetAdjustmentView:
        return budgets.adjustment(authorize(request, id, "budget_adjustment.approve"), id)

    @router.post(
        "/budget-adjustments/{id}/decision",
        response_model=BudgetScopeView,
        operation_id="decideBudgetAdjustment",
    )
    def decide_budget_adjustment(
        id: UUID,
        request: Request,
        body: BudgetApprovalInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> BudgetScopeView:
        return budgets.decide_adjustment(
            authorize(request, id, "budget_adjustment.approve"), id, body, key
        )

    @router.get(
        "/usage/summary",
        response_model=UsageSummary,
        operation_id="readUsageSummary",
    )
    def usage_summary(
        request: Request,
        since: datetime,
        until: datetime,
        application_id: UUID | None = None,
    ) -> UsageSummary:
        context = collection_authority(request, "usage.read")
        return queries.summary(context, since=since, until=until, application_id=application_id)

    @router.get(
        "/usage/models/summary",
        response_model=list[ModelUsageSummary],
        operation_id="readModelUsageTotals",
    )
    def model_usage_totals(
        request: Request,
        since: datetime,
        until: datetime,
    ) -> list[ModelUsageSummary]:
        context = collection_authority(request, "usage.read")
        return queries.model_totals(context, since=since, until=until)

    @router.get(
        "/usage/models/{id}/summary",
        response_model=ModelUsageSummary,
        operation_id="readModelUsageSummary",
    )
    def model_usage_summary(
        id: UUID,
        request: Request,
        since: datetime,
        until: datetime,
    ) -> ModelUsageSummary:
        context = authorize(request, id, "usage.read")
        return queries.model_summary(context, id, since=since, until=until)

    @router.get(
        "/usage/calls",
        response_model=ModelCallPage,
        operation_id="listUsageCalls",
    )
    def usage_calls(
        request: Request,
        call_id: UUID | None = None,
        run_id: UUID | None = None,
        application_id: UUID | None = None,
        mine: bool = False,
        since: AwareDatetime | None = None,
        until: AwareDatetime | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ModelCallPage:
        context = collection_authority(request, "usage.read")
        return queries.calls(
            context,
            call_id=call_id,
            run_id=run_id,
            application_id=application_id,
            mine=mine,
            since=since,
            until=until,
            limit=limit,
        )

    @router.get(
        "/usage/calls/{id}",
        response_model=ModelCallView,
        operation_id="getUsageCall",
    )
    def usage_call(id: UUID, request: Request) -> ModelCallView:
        if usage_call_read is not None:
            return usage_call_read(request, id)
        return queries.call(authorize(request, id, "usage.read"), id)

    if usage_original_receipt is not None:
        original_receipt = usage_original_receipt

        @router.post(
            "/usage/calls/{id}/original-receipt",
            response_model=ModelCallView,
            operation_id="reconcileModelVerificationCall",
        )
        def reconcile_usage_call(
            id: UUID,
            request: Request,
            response: Response,
            key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
            expected_version: Annotated[
                str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$'),
            ] = None,
        ) -> ModelCallView:
            call = original_receipt(request, id, expected(request, expected_version), key)
            response.headers["ETag"] = f'"{call.version}"'
            return call

    @router.get(
        "/model-access",
        response_model=ModelAccessPage,
        operation_id="listModelAccess",
    )
    def list_model_access(
        request: Request,
        model_id: UUID | None = None,
        application_id: UUID | None = None,
        status: Annotated[
            str | None,
            Query(pattern="^(Pending|Authorized|Rejected|Revoked|Expired)$"),
        ] = None,
    ) -> ModelAccessPage:
        context = collection_authority(request, "model.access.read")
        return ModelAccessPage(
            items=access.list_records(
                context,
                model_id=model_id,
                application_id=application_id,
                status=cast(Any, status),
            ),
            as_of=datetime.now(UTC),
        )

    @router.post(
        "/model-access",
        response_model=ModelAccessRecord,
        status_code=201,
        operation_id="requestModelAccess",
    )
    def request_model_access(
        request: Request,
        body: ModelAccessDefinition,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> ModelAccessRecord:
        context = authorize(request, body.model_id, "model.access.request")
        return access.request(context, body, key)

    @router.post(
        "/model-access/{id}/decision",
        response_model=ModelAccessRecord,
        operation_id="decideModelAccess",
    )
    def decide_model_access(
        id: UUID,
        request: Request,
        body: AccessDecisionInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> ModelAccessRecord:
        context = authorize(request, id, "model.access.approve")
        return access.decide(
            context,
            id,
            decision=cast(Any, body.decision),
            expected_version=body.expected_version,
            reason=body.reason,
            key=key,
        )

    @router.post(
        "/model-access/{id}/revoke",
        response_model=ModelAccessRecord,
        operation_id="revokeModelAccess",
    )
    def revoke_model_access(
        id: UUID,
        request: Request,
        body: AccessRevokeInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> ModelAccessRecord:
        context = authorize(request, id, "model.access.revoke")
        return access.revoke(
            context,
            id,
            expected_version=body.expected_version,
            reason=body.reason,
            key=key,
        )

    application.include_router(router)


__all__ = [
    "AccessDecisionInput",
    "AccessRevokeInput",
    "CredentialRotationPage",
    "ModelAccessPage",
    "RotationRecoverInput",
    "RotationRequestInput",
    "RotationVerifyInput",
    "install_model_management",
]

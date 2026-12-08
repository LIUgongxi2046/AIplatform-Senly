from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from senly.contracts.data_models import DataValidateInput, DataValidationResult
from senly.contracts.data_models import RuleView as DataRuleView
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.ontology import store
from senly.ontology.models import (
    ActionRuleInput,
    ConsumerPage,
    DisableInput,
    ImpactView,
    ObjectCreateInput,
    ObjectPage,
    ObjectStatus,
    ObjectView,
    OntologyFailureCode,
    PublishInput,
    RelationPage,
    RuleCreateInput,
    RulePage,
    RulePatchInput,
    RuleView,
    ValidateInput,
)
from senly.ontology.rule_validation import RuleValidationScheduler
from senly.ontology.service import OntologyFailure, OntologyService

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]
ExpectedVersion = Annotated[
    str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')
]


def install_ontology(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    display_name: Callable[[UUID], str | None] | None = None,
    ensure_tables: bool = False,
    validation: RuleValidationScheduler | None = None,
) -> None:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("ontology 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = OntologyService(
        engine, audit, policies, principal_name=display_name, validation=validation
    )

    router = APIRouter()

    @application.exception_handler(OntologyFailure)
    async def ontology_failure(request: Request, error: OntologyFailure) -> JSONResponse:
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
            raise OntologyFailure(
                403, OntologyFailureCode.DENIED.value, "当前请求超出授权动作"
            )
        return authenticated, context

    def etag(response: Response, version: str) -> None:
        response.headers["ETag"] = '"' + version + '"'

    def expected(header: str | None) -> str | None:
        return None if header is None else header[1:-1]

    def require_action_dependencies(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None,
        cookie: str | None,
        context: TrustedExecutionContext,
        body: RuleCreateInput | ActionRuleInput,
    ) -> None:
        if not isinstance(body, ActionRuleInput):
            return
        for resource, action in (
            (body.definition.tool_binding.resource_id, "tool.read"),
            (body.definition.source_id, "source_connection.read"),
        ):
            _, dependency = context_for(request, credentials, cookie, resource, action)
            if (
                dependency.resource_id != resource
                or dependency.environment_id != context.environment_id
                or dependency.organization_id != context.organization_id
                or dependency.executor_id != context.executor_id
                or dependency.initiator_id != context.initiator_id
                or dependency.purpose != context.purpose
            ):
                raise OntologyFailure(
                    403, OntologyFailureCode.DENIED.value, "动作引用超出当前主体使用范围"
                )

    # 业务对象

    @router.get(
        "/api/v1/objects",
        response_model=ObjectPage,
        operation_id="listObjects",
        openapi_extra={"x-permission": "business_object.read"},
    )
    def list_objects(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: ObjectStatus | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ObjectPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "business_object.read"
        )
        return service.list_objects(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.post(
        "/api/v1/objects",
        response_model=ObjectView,
        status_code=201,
        operation_id="createObject",
        openapi_extra={"x-permission": "business_object.create"},
    )
    def create_object(
        body: ObjectCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ObjectView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "business_object.create"
        )
        view = service.create_object(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/objects/{object_id}",
        response_model=ObjectView,
        operation_id="getObject",
        openapi_extra={"x-permission": "business_object.read"},
    )
    def get_object(
        object_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ObjectView:
        _, context = context_for(
            request, credentials, cookie, object_id, "business_object.read"
        )
        return service.get_object(context, str(object_id))

    @router.patch(
        "/api/v1/objects/{object_id}",
        response_model=ObjectView,
        operation_id="updateObject",
        openapi_extra={"x-permission": "business_object.update_draft"},
    )
    def patch_object(
        object_id: UUID,
        body: ObjectCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        if_match: ExpectedVersion = None,
    ) -> ObjectView:
        _, context = context_for(
            request, credentials, cookie, object_id, "business_object.update_draft"
        )
        view = service.patch_object(
            context, str(object_id), body, expected(if_match) or "1"
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/objects/{object_id}/validate",
        response_model=ObjectView,
        operation_id="validateObject",
        openapi_extra={"x-permission": "business_object.validate"},
    )
    def validate_object(
        object_id: UUID,
        body: ValidateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ObjectView:
        _, context = context_for(
            request, credentials, cookie, object_id, "business_object.validate"
        )
        view = service.validate_object(context, str(object_id), body, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/objects/{object_id}/publish",
        response_model=ObjectView,
        operation_id="publishObject",
        openapi_extra={"x-permission": "business_object.publish"},
    )
    def publish_object(
        object_id: UUID,
        body: PublishInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ObjectView:
        _, context = context_for(
            request, credentials, cookie, object_id, "business_object.publish"
        )
        view = service.publish_object(context, str(object_id), body, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/objects/{object_id}/disable",
        response_model=ObjectView,
        operation_id="disableObject",
        openapi_extra={"x-permission": "business_object.disable"},
    )
    def disable_object(
        object_id: UUID,
        body: DisableInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ObjectView:
        _, context = context_for(
            request, credentials, cookie, object_id, "business_object.disable"
        )
        view = service.disable_object(context, str(object_id), body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/objects/{object_id}/consumers",
        response_model=ConsumerPage,
        operation_id="listObjectConsumers",
        openapi_extra={"x-permission": "business_object.read"},
    )
    def list_object_consumers(
        object_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ConsumerPage:
        _, context = context_for(
            request, credentials, cookie, object_id, "business_object.read"
        )
        return service.list_consumers(context, str(object_id))

    @router.get(
        "/api/v1/objects/{object_id}/impact",
        response_model=ImpactView,
        operation_id="getObjectImpact",
        openapi_extra={"x-permission": "business_object.read"},
    )
    def get_object_impact(
        object_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ImpactView:
        _, context = context_for(
            request, credentials, cookie, object_id, "business_object.read"
        )
        return service.impact(context, str(object_id))

    @router.get(
        "/api/v1/relations",
        response_model=RelationPage,
        operation_id="listRelations",
        openapi_extra={"x-permission": "business_object.read"},
    )
    def list_relations(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> RelationPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "business_object.read"
        )
        return service.list_relations(context)

    # 业务规则

    @router.get(
        "/api/v1/rules",
        response_model=RulePage,
        operation_id="listRules",
        openapi_extra={"x-permission": "business_rule.read"},
    )
    def list_rules(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: ObjectStatus | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> RulePage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "business_rule.read"
        )
        return service.list_rules(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.post(
        "/api/v1/rules",
        response_model=RuleView,
        status_code=201,
        operation_id="createRule",
        openapi_extra={"x-permission": "business_rule.create"},
    )
    def create_rule(
        body: RuleCreateInput | ActionRuleInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> RuleView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "business_rule.create"
        )
        require_action_dependencies(request, credentials, cookie, context, body)
        view = service.create_rule(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/rules/{rule_id}",
        response_model=RuleView,
        operation_id="getRule",
        openapi_extra={"x-permission": "business_rule.read"},
    )
    def get_rule(
        rule_id: UUID,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        revision: Annotated[str | None, Query(pattern="^[1-9][0-9]*$", max_length=19)] = None,
    ) -> RuleView:
        _, context = context_for(
            request, credentials, cookie, rule_id, "business_rule.read"
        )
        view = service.get_rule(context, str(rule_id), revision=revision)
        etag(response, view.version)
        return view

    @router.patch(
        "/api/v1/rules/{rule_id}",
        response_model=RuleView,
        operation_id="patchRule",
        openapi_extra={"x-permission": "business_rule.update_draft"},
    )
    def patch_rule(
        rule_id: UUID,
        body: RulePatchInput | ActionRuleInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        if_match: ExpectedVersion = None,
    ) -> RuleView:
        _, context = context_for(
            request, credentials, cookie, rule_id, "business_rule.update_draft"
        )
        version = expected(if_match)
        if version is None:
            raise OntologyFailure(428, "VERSION_REQUIRED", "修改规则草稿需要当前版本")
        require_action_dependencies(request, credentials, cookie, context, body)
        view = service.patch_rule(context, str(rule_id), body, version)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/rules/{rule_id}/validate",
        response_model=RuleView | DataRuleView,
        operation_id="validateRule",
        responses={202: {"model": DataRuleView}},
        openapi_extra={
            "x-permission": "business_rule.validate",
            "x-required-readback": "getRuleValidationResult",
        },
    )
    def validate_rule(
        rule_id: UUID,
        body: ValidateInput | DataValidateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> RuleView | DataRuleView:
        _, context = context_for(
            request, credentials, cookie, rule_id, "business_rule.validate"
        )
        if isinstance(body, DataValidateInput):
            accepted = service.schedule_rule_validation(
                context, rule_id, body, key, expected(if_match)
            )
            etag(response, accepted.version)
            response.status_code = 202
            return accepted
        view = service.validate_rule(
            context, str(rule_id), body, key, expected_version=expected(if_match)
        )
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/rules/{rule_id}/validations/{operation_id}",
        operation_id="getRuleValidationResult",
        openapi_extra={"x-permission": "business_rule.read"},
    )
    def read_rule_validation(
        rule_id: UUID,
        operation_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> DataValidationResult:
        _, context = context_for(request, credentials, cookie, rule_id, "business_rule.read")
        return service.read_rule_validation(context, rule_id, operation_id)

    @router.post(
        "/api/v1/rules/{rule_id}/publish",
        response_model=RuleView,
        operation_id="publishRule",
        openapi_extra={"x-permission": "business_rule.publish"},
    )
    def publish_rule(
        rule_id: UUID,
        body: PublishInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> RuleView:
        _, context = context_for(
            request, credentials, cookie, rule_id, "business_rule.publish"
        )
        view = service.publish_rule(
            context, str(rule_id), body, key, expected_version=expected(if_match)
        )
        etag(response, view.version)
        return view

    application.include_router(router)

    from senly.ontology.governance_api import governance_routes

    def authorize_governance(
        request: Request, credentials: HTTPAuthorizationCredentials | None,
        resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        return context_for(request, credentials, None, resource, action)[1]

    application.include_router(governance_routes(engine, authorize_governance))

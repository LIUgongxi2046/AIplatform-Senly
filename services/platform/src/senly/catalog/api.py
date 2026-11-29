from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Annotated, cast
from uuid import UUID
from zoneinfo import ZoneInfoNotFoundError

from cronsim import CronSimError
from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, JsonValue
from senly.assets.revisions import AssetService
from senly.contracts import catalog_wire_models
from senly.contracts.catalog_models import (
    ApplicationCreateInput,
    ApplicationKind,
    ApplicationPage,
    ApplicationPatchInput,
    ApplicationView,
    CatalogPublishInput,
    CatalogReviewInput,
    CatalogStatus,
    CatalogSubmitInput,
    ProjectCreateInput,
    ProjectDevelopmentState,
    ProjectPage,
    ProjectPatchInput,
    ProjectSort,
    ProjectView,
)
from senly.contracts.core_models import Kind
from senly.contracts.metering_models import ModelCallView
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.registry import SchemaRegistry
from senly.contracts.workflow_legacy_models import LegacyWorkflowPackage
from senly.contracts.workflow_models import ApplicationWorkflowInput, ApplicationWorkflowView
from senly.contracts.workflow_package_models import (
    WorkflowPackage,
    WorkflowPackageCopy,
    WorkflowPackageReplacement,
)
from senly.identity.authorization import trusted_request_identity
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.model_gateway.errors import ModelVersionRequired
from senly.quality.evaluation import EvaluationService
from senly.runtime.cursors import CursorCodec
from senly.runtime.errors import CursorUnavailable
from senly.runtime.schema_debug import (
    SchemaDebug,
    SchemaDebugHistory,
    SchemaDebugInput,
    SchemaDebugView,
    WorkflowModelIdentity,
    WorkflowResumeProof,
)
from senly.runtime.service import RunService
from senly.runtime.workflow_debug import WorkflowDebugPlan
from sqlalchemy.engine import Connection, Engine

from .drafts import CatalogDrafts, CatalogFailure, DraftKind, DraftView, KnowledgeDependencyReader
from .releases import ApplicationReleases
from .reviews import ApplicationReviews

type Authorize = Callable[[Request, UUID, str], TrustedExecutionContext]
type CollectionAuthority = Callable[[Request, str], TrustedExecutionContext]
type TransactionAuthority = Callable[
    [Request, Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext
]
type IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
type IfMatch = Annotated[str | None, Header(alias="If-Match", pattern='^"[1-9][0-9]{0,18}"$')]
type Revision = Annotated[str | None, Query(pattern="^[1-9][0-9]{0,18}$")]

CATALOG_SCHEMA = "urn:senly:lld:catalog:1.0.0#/$defs/"


async def _workflow_payload(request: Request) -> JsonValue:
    return cast(JsonValue, await request.json())


type WorkflowPayload = Annotated[JsonValue, Depends(_workflow_payload)]


class DirectoryQuery(BaseModel):
    cursor: Annotated[str | None, Field(min_length=1)] = None
    limit: Annotated[int, Field(ge=1, le=100)] = 20
    status: CatalogStatus | None = None


class ProjectQuery(DirectoryQuery):
    search: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    business_domain_ref: UUID | None = None
    application_kind: ApplicationKind | None = None
    development_state: ProjectDevelopmentState | None = None
    development_blocked: bool | None = None
    sort: ProjectSort = ProjectSort.UPDATED_DESC
    owner_id: UUID | None = None


class ApplicationQuery(DirectoryQuery):
    project_id: UUID | None = None
    kind: ApplicationKind | None = None


def _revision(value: str) -> int:
    number = int(value)
    if number > 9223372036854775807:
        raise CatalogFailure(422, "INVALID_CATALOG_VERSION", "修订编号超出支持范围")
    return number


def _expected(value: str | None) -> int:
    if value is None:
        raise CatalogFailure(428, "CATALOG_VERSION_REQUIRED", "修改草稿需要当前 If-Match 版本")
    return _revision(value[1:-1])


def install_catalog(
    application: FastAPI, engine: Engine, schemas: SchemaRegistry, authorize: Authorize,
    collection_authority: CollectionAuthority, cursors: CursorCodec, *,
    authorize_in_transaction: TransactionAuthority,
    evaluation_runtime: RunService,
    knowledge_dependency: KnowledgeDependencyReader | None = None,
    schema_debug: SchemaDebug | None = None,
    assets: AssetService | None = None,
) -> None:
    identity = cast(IdentityService, application.state.identity_service)
    router = APIRouter(prefix="/api/v1")

    @application.exception_handler(CatalogFailure)
    async def failure(request: Request, error: CatalogFailure) -> JSONResponse:
        return JSONResponse(ErrorEnvelope(
            code=error.code, request_id=request.state.request_id, message=str(error),
            recovery_action=RecoveryAction.READ_CURRENT, retryable=False, related_refs=[],
        ).model_dump(mode="json"), status_code=error.status_code)

    @application.exception_handler(CronSimError)
    async def invalid_cron(request: Request, _error: CronSimError) -> JSONResponse:
        return await failure(request, CatalogFailure(
            422, "CATALOG_TRIGGER_CRON_INVALID", "请输入有效的五段 Cron 表达式",
        ))

    @application.exception_handler(ZoneInfoNotFoundError)
    async def invalid_timezone(request: Request, _error: ZoneInfoNotFoundError) -> JSONResponse:
        return await failure(request, CatalogFailure(
            422, "CATALOG_TRIGGER_TIMEZONE_INVALID", "请输入有效的 IANA 时区",
        ))

    @application.exception_handler(CursorUnavailable)
    async def invalid_cursor(request: Request, error: CursorUnavailable) -> JSONResponse:
        return await failure(request, CatalogFailure(410, "CURSOR_EXPIRED", str(error)))

    @application.exception_handler(PermissionError)
    async def permission_denied(request: Request, _error: PermissionError) -> JSONResponse:
        return await failure(request, CatalogFailure(
            403, "RESOURCE_DENIED", "当前主体没有所需资源权限",
        ))

    def drafts(request: Request) -> CatalogDrafts:
        return CatalogDrafts(
            engine, lambda conn, ctx, resource, action: authorize_in_transaction(
                request, conn, ctx, resource, action,
            ), cursors, schemas, knowledge_dependency,
        )

    def evaluations(request: Request) -> EvaluationService:
        return EvaluationService(evaluation_runtime, AssetService(
            evaluation_runtime.engine, schemas, lambda conn, authority, resource, action:
            authorize_in_transaction(request, conn, authority, resource, action),
        ), timedelta(hours=1))

    def validated(model: BaseModel) -> None:
        schemas.validate_reference(
            CATALOG_SCHEMA + type(model).__name__,
            model.model_dump(mode="json"),
        )

    def output(response: Response, body: DraftView) -> DraftView:
        validated(body)
        response.headers["ETag"] = f'"{body.version}"'
        return body

    def visible(
        request: Request, connection: Connection, context: TrustedExecutionContext, *,
        application_action: str = "application.read",
    ) -> dict[DraftKind, list[UUID]]:
        authenticated = trusted_request_identity(request)
        store = identity.store
        if isinstance(store, PostgresIdentityStore):
            read_identity = partial(store.read_identity_in_transaction, connection, restricted_locks=True)
            current = identity.validate_current(
                authenticated, read_identity, partial(store.is_token_revoked_in_transaction, connection),
                partial(store.read_session_in_transaction, connection, restricted_locks=True),
            )
        else:
            read_identity = store.read_identity
            current = identity.read_current(authenticated)
        now = datetime.now(UTC)
        result: dict[DraftKind, list[UUID]] = {"project": [], "application": []}
        for kind in result:
            action = application_action if kind == "application" else "project.read"
            result[kind] = [
                grant.resource_id for grant in current.grants
                if grant.action == action and grant.environment_id == context.environment_id
                and grant.organization_id == context.organization_id
                and grant.purpose == context.purpose
                and grant.revoked_at is None and grant.valid_from <= now < grant.valid_until
            ]
            if context.delegation_id is not None:
                result[kind] = [resource for resource in result[kind] if isinstance(
                    identity.check_authorization(current, AccessRequest(
                        environment_id=context.environment_id,
                        organization_id=context.organization_id,
                        resource_id=resource, action=action, purpose=context.purpose,
                        delegation_id=context.delegation_id,
                    ), read_identity), TrustedExecutionContext,
                )]
        return result

    def directory(
        request: Request, kind: DraftKind, query: DirectoryQuery,
    ) -> tuple[list[DraftView], str | None, datetime]:
        context = collection_authority(request, f"{kind}.read")
        return drafts(request).list_page(
            context, kind, lambda connection: visible(request, connection, context),
            query.model_dump(mode="json", exclude={"cursor", "limit"}), query.cursor, query.limit,
            debug_counts=schema_debug.project_counts if schema_debug is not None else None,
            debuggable=lambda connection: visible(
                request, connection, context, application_action="application.debug",
            )["application"],
        )

    @router.get("/projects", response_model=ProjectPage, operation_id="listProjects",
                openapi_extra={"x-permission": "project.read"})
    def list_projects(request: Request, query: Annotated[ProjectQuery, Query()]) -> ProjectPage:
        items, cursor, as_of = directory(request, "project", query)
        page = ProjectPage(items=cast(list[ProjectView], items), next_cursor=cursor, as_of=as_of)
        validated(page)
        return page

    @router.get("/applications", response_model=ApplicationPage, operation_id="listApplications",
                openapi_extra={"x-permission": "application.read"})
    def list_applications(
        request: Request, query: Annotated[ApplicationQuery, Query()],
    ) -> ApplicationPage:
        items, cursor, as_of = directory(request, "application", query)
        page = ApplicationPage(
            items=cast(list[ApplicationView], items), next_cursor=cursor, as_of=as_of,
        )
        validated(page)
        return page

    @router.post("/projects", response_model=ProjectView, operation_id="createProject",
                 status_code=201, openapi_extra={"x-permission": "project.create"})
    def create_project(
        request: Request, response: Response, body: ProjectCreateInput, key: IdempotencyKey,
    ) -> DraftView:
        context = collection_authority(request, "project.create")
        return output(response, drafts(request).create(context, body, key))

    @router.post(
        "/applications", response_model=ApplicationView, operation_id="createApplication",
        status_code=201, openapi_extra={"x-permission": "application.create"},
    )
    def create_application(
        request: Request, response: Response, body: ApplicationCreateInput, key: IdempotencyKey,
    ) -> DraftView:
        context = collection_authority(request, "application.create")
        return output(response, drafts(request).create(context, body, key))

    @router.get("/projects/{id}", response_model=ProjectView, operation_id="getProject",
                openapi_extra={"x-permission": "project.read"})
    def get_project(
        request: Request, response: Response, id: UUID, revision: Revision = None,
    ) -> DraftView:
        context = authorize(request, id, "project.read")
        return output(response, drafts(request).get(
            context, "project", id, _revision(revision) if revision is not None else None,
        ))

    @router.get("/applications/{id}", response_model=ApplicationView, operation_id="getApplication",
                openapi_extra={"x-permission": "application.read"})
    def get_application(
        request: Request, response: Response, id: UUID, revision: Revision = None,
        published: bool = False,
    ) -> DraftView:
        context = authorize(request, id, "application.read")
        return output(response, drafts(request).get(
            context, "application", id, _revision(revision) if revision is not None else None,
            published=published,
        ))

    @router.patch("/projects/{id}", response_model=ProjectView, operation_id="updateProject",
                  openapi_extra={"x-permission": "project.update_draft"})
    def update_project(
        request: Request, response: Response, id: UUID, body: ProjectPatchInput,
        key: IdempotencyKey, expected: IfMatch = None,
    ) -> DraftView:
        context = authorize(request, id, "project.update_draft")
        return output(response, drafts(request).patch(context, id, body, _expected(expected), key))

    @router.patch("/applications/{id}", response_model=ApplicationView,
                  operation_id="updateApplication",
                  openapi_extra={"x-permission": "application.update_draft"})
    def update_application(
        request: Request, response: Response, id: UUID, body: ApplicationPatchInput,
        key: IdempotencyKey, expected: IfMatch = None,
    ) -> DraftView:
        context = authorize(request, id, "application.update_draft")
        return output(response, drafts(request).patch(context, id, body, _expected(expected), key))

    @router.post(
        "/applications/{id}/submit", response_model=ApplicationView, status_code=202,
        operation_id="submitApplication", openapi_extra={"x-permission": "application.submit"},
    )
    def submit_application(
        request: Request, response: Response, id: UUID, body: CatalogSubmitInput,
        key: IdempotencyKey, expected: IfMatch = None,
    ) -> DraftView:
        context = authorize(request, id, "application.submit")
        validated(body)
        return output(response, drafts(request).submit_application(
            context, id, body, _expected(expected), key,
        ))

    @router.post(
        "/applications/{id}/review", response_model=ApplicationView,
        operation_id="reviewApplication", openapi_extra={"x-permission": "application.review"},
    )
    def review_application(
        request: Request, response: Response, id: UUID, body: CatalogReviewInput,
        key: IdempotencyKey, expected: IfMatch = None,
    ) -> DraftView:
        context = authorize(request, id, "application.review")
        current = identity.read_current(trusted_request_identity(request))
        if current.principal.kind is not Kind.EMPLOYEE:
            raise PermissionError("应用签核需要员工身份")
        validated(body)
        revision = ApplicationReviews(evaluations(request)).record(
            context, id, body, _expected(expected), key,
        )
        read = authorize(request, id, "application.read")
        return output(response, drafts(request).get(read, "application", id, revision))

    @router.post(
        "/applications/{id}/publish", response_model=ApplicationView,
        operation_id="publishApplication", openapi_extra={"x-permission": "application.publish"},
    )
    def publish_application(
        request: Request, response: Response, id: UUID, body: CatalogPublishInput,
        key: IdempotencyKey, expected: IfMatch = None,
    ) -> DraftView:
        context = authorize(request, id, "application.publish")
        current = identity.read_current(trusted_request_identity(request))
        if current.principal.kind is not Kind.EMPLOYEE:
            raise PermissionError("应用发布需要员工身份")
        validated(body)
        revision = _expected(expected)
        manifest_id = ApplicationReleases(
            evaluations(request),
            model_gateway=schema_debug.model_gateway if schema_debug is not None else None,
        ).publish(
            context, id, body, revision, key,
        )
        read = authorize(request, id, "application.read")
        return output(response, drafts(request).get(
            read, "application", id, revision, release_manifest=manifest_id,
        ))

    def validate_workflow_input(definition: str, payload: JsonValue) -> None:
        if not schemas.is_valid_reference(CATALOG_SCHEMA + definition, payload):
            raise CatalogFailure(
                422, "CATALOG_WORKFLOW_SCHEMA_INVALID", "工作流内容不满足登记的字段类型或结构",
            )

    def encode_workflow_output[T: BaseModel](definition: type[T], model: BaseModel) -> T:
        payload = model.model_dump(mode="json", exclude_unset=True)
        schemas.validate_reference(CATALOG_SCHEMA + definition.__name__, payload)
        return definition.model_validate(payload)

    def workflow_output(
        response: Response, body: ApplicationWorkflowView,
    ) -> catalog_wire_models.ApplicationWorkflowView:
        view = encode_workflow_output(catalog_wire_models.ApplicationWorkflowView, body)
        response.headers["ETag"] = f'"{body.application_revision}"'
        return view

    @router.get(
        "/applications/{id}/workflow", response_model=catalog_wire_models.ApplicationWorkflowView,
        response_model_exclude_unset=True, operation_id="getApplicationWorkflow",
        openapi_extra={"x-permission": "application.read"},
    )
    def get_application_workflow(
        request: Request, response: Response, id: UUID, revision: Revision = None,
    ) -> catalog_wire_models.ApplicationWorkflowView:
        context = authorize(request, id, "application.read")
        selected = _revision(revision) if revision is not None else None
        return workflow_output(response, drafts(request).workflow(context, id, selected))

    @router.put(
        "/applications/{id}/workflow", response_model=catalog_wire_models.ApplicationWorkflowView,
        response_model_exclude_unset=True, operation_id="saveApplicationWorkflow",
        openapi_extra={"x-permission": "application.update_draft"},
    )
    def save_application_workflow(
        request: Request, response: Response, id: UUID, draft: ApplicationWorkflowInput,
        payload: WorkflowPayload, key: IdempotencyKey, expected: IfMatch = None,
    ) -> catalog_wire_models.ApplicationWorkflowView:
        context = authorize(request, id, "application.update_draft")
        validate_workflow_input("ApplicationWorkflowInput", payload)
        return workflow_output(
            response, drafts(request).save_workflow(context, id, draft, _expected(expected), key),
        )

    @router.get(
        "/applications/{id}/workflow-package", response_model=catalog_wire_models.WorkflowPackage,
        response_model_exclude_unset=True, operation_id="exportWorkflowPackage",
        openapi_extra={"x-permission": "application.export"},
    )
    def export_workflow_package(
        request: Request, response: Response, id: UUID, revision: Revision = None,
    ) -> catalog_wire_models.WorkflowPackage:
        context = authorize(request, id, "application.export")
        selected = _revision(revision) if revision is not None else None
        package, version = drafts(request).export_package(context, id, selected)
        response.headers["ETag"] = f'"{version}"'
        response.headers["Cache-Control"] = "no-store"
        return encode_workflow_output(catalog_wire_models.WorkflowPackage, package)

    @router.post(
        "/applications/{id}/preview-workflow-package",
        response_model=catalog_wire_models.WorkflowPackagePreview,
        response_model_exclude_unset=True, operation_id="previewWorkflowPackage",
        openapi_extra={"x-permission": "application.read"},
    )
    def preview_workflow_package(
        request: Request, id: UUID, body: WorkflowPackage | LegacyWorkflowPackage,
        payload: WorkflowPayload,
    ) -> catalog_wire_models.WorkflowPackagePreview:
        context = authorize(request, id, "application.read")
        validate_workflow_input("WorkflowPackagePreviewInput", payload)
        preview = drafts(request).preview_package(context, id, body)
        return encode_workflow_output(catalog_wire_models.WorkflowPackagePreview, preview)

    @router.put(
        "/applications/{id}/workflow-package",
        response_model=catalog_wire_models.ApplicationWorkflowView,
        response_model_exclude_unset=True, operation_id="replaceWorkflowPackage",
        openapi_extra={"x-permission": "application.update_draft"},
    )
    def replace_workflow_package(
        request: Request, response: Response, id: UUID, body: WorkflowPackageReplacement,
        payload: WorkflowPayload, key: IdempotencyKey, expected: IfMatch = None,
    ) -> catalog_wire_models.ApplicationWorkflowView:
        context = authorize(request, id, "application.update_draft")
        validate_workflow_input("WorkflowPackageReplacement", payload)
        return workflow_output(
            response, drafts(request).save_workflow(context, id, body, _expected(expected), key),
        )

    @router.post(
        "/applications/{id}/copy-workflow-package", response_model=ApplicationView,
        status_code=201, operation_id="copyWorkflowPackage",
        openapi_extra={"x-permission": "application.create"},
    )
    def copy_workflow_package(
        request: Request, response: Response, id: UUID, body: WorkflowPackageCopy,
        payload: WorkflowPayload, key: IdempotencyKey, expected: IfMatch = None,
    ) -> DraftView:
        context = collection_authority(request, "application.create")
        validate_workflow_input("WorkflowPackageCopy", payload)
        return output(
            response, drafts(request).copy_package(context, id, body, _expected(expected), key),
        )

    if schema_debug is not None and assets is not None:
        debug_service, asset_service = schema_debug, assets

        def debug_guard(
            request: Request, *contexts: TrustedExecutionContext,
        ) -> Callable[[Connection], None]:
            def revalidate(connection: Connection) -> None:
                for context in contexts:
                    current = authorize_in_transaction(
                        request, connection, context, context.resource_id, context.action,
                    )
                    if current.model_copy(update={"checked_at": context.checked_at}) != context:
                        raise CatalogFailure(409, "CATALOG_AUTHORITY_CHANGED", "当前权限已经变化")
            return revalidate

        @router.post(
            "/applications/{id}/debug-runs", response_model=SchemaDebugView, status_code=201,
            operation_id="startSchemaDebug", openapi_extra={"x-permission": "application.debug"},
            response_model_exclude_unset=True,
        )
        def start_schema_debug(
            request: Request, id: UUID, body: SchemaDebugInput, key: IdempotencyKey,
        ) -> SchemaDebugView:
            context = authorize(request, id, "application.debug")
            app = drafts(request).debug_application(
                context, id, _revision(body.application_revision),
            )
            app_read = authorize(request, id, "application.read")
            project_read = authorize(request, app.project_id, "project.read")
            asset_id = app.definition.input_schema_ref
            asset_read = authorize(request, asset_id, "asset_content.read")
            content = asset_service.get_content(asset_read, asset_id)
            sources: list[TrustedExecutionContext] = []
            workflow = None
            model_context = None
            model_identity = None
            agent_skills = None
            if body.scope == "workflow":
                graph = drafts(request).workflow(
                    app_read, id, _revision(app.revision), shared_sources=sources,
                )
                shared_content = next((
                    source.resource_id for source in sources
                    if source.action == "asset_content.read"
                ), None)
                output_id = app.definition.output_schema_ref
                output_read = authorize(request, output_id, "asset_content.read")
                output = asset_service.get_content(output_read, output_id)
                sources.append(output_read)
                plan = WorkflowDebugPlan.compile(graph, shared_content)
                authentication = trusted_request_identity(request)
                model_identity = WorkflowModelIdentity(
                    authentication=authentication,
                    scope=identity.session_view(authentication).current_scope,
                )
                if plan.model_node_ids:
                    policy = app.definition.inference_policy
                    if policy is None:
                        raise CatalogFailure(
                            422, "DEBUG_WORKFLOW_MODEL_POLICY_REQUIRED",
                            "模型调试需要当前修订的推理策略",
                        )
                    initiator = identity.store.read_principal(
                        context.environment_id, context.initiator_id,
                    )
                    if initiator is None or initiator.principal.kind is not Kind.EMPLOYEE:
                        raise PermissionError("模型调试需要当前员工发起")
                    primary = policy.primary_model.resource_id
                    model_context = authorize(request, primary, "model.call")
                    model_read = authorize(request, primary, "model.read")
                    debug_service.require_model_plan(plan, policy, model_read, model_context, app)
                    sources.extend((model_context, model_read))
                    agent_skills = debug_service.bind_workflow_skills(plan, app, context)
                    skill_sources = {
                        pair for bindings in agent_skills.values() for binding in bindings
                        for pair in (
                            (binding.skill.asset_id, "skill.read"),
                            (binding.skill.asset_id, "asset_revision.read"),
                            (binding.skill.revision_id, "asset_revision.read"),
                            (binding.context_profile.asset_id, "context_profile.read"),
                            (binding.context_profile.asset_id, "asset_revision.read"),
                            (binding.context_profile.revision_id, "asset_revision.read"),
                        )
                    }
                    sources.extend(authorize(request, resource, action)
                                   for resource, action in sorted(skill_sources))
                for node in plan.nodes.values():
                    if node.review is None:
                        continue
                    record = identity.store.read_principal(
                        context.environment_id, node.review.principal_id,
                    )
                    now = datetime.now(UTC)
                    if (
                        record is None or not record.enabled
                        or record.principal.kind is not Kind.EMPLOYEE
                        or not any(
                            membership.organization_id == context.organization_id
                            and membership.environment_id == context.environment_id
                            and membership.valid_from <= now
                            and (membership.valid_until is None or now < membership.valid_until)
                            for membership in record.memberships
                        )
                    ):
                        raise CatalogFailure(
                            422, "DEBUG_WORKFLOW_RECIPIENT_UNAVAILABLE", "接收员工不在当前组织范围",
                        )
                workflow = (plan, output)
            authorities = (context, app_read, project_read, asset_read, *sources)
            return debug_service.start(
                context, app, content, body, key, UUID(str(request.state.request_id)),
                debug_guard(request, *authorities), workflow=workflow, authorities=authorities,
                model_context=model_context,
                model_identity=model_identity,
                agent_skills=agent_skills,
            )

        @router.get(
            "/applications/{id}/debug-runs", response_model=SchemaDebugHistory,
            operation_id="listSchemaDebugRuns", openapi_extra={"x-permission": "application.debug"},
            response_model_exclude_unset=True,
        )
        def list_schema_debug_runs(
            request: Request, id: UUID, limit: Annotated[int, Query(ge=1, le=50)] = 20,
            run_id: UUID | None = None,
            cursor: Annotated[str | None, Query(min_length=1)] = None,
        ) -> SchemaDebugHistory:
            context = authorize(request, id, "application.debug")
            app = drafts(request).debug_application(context, id, None)

            def require_source(connection: Connection, resource: UUID, action: str) -> None:
                authorize_in_transaction(request, connection, context, resource, action)

            return debug_service.history(
                context, limit, debug_guard(
                    request, context, authorize(request, id, "application.read"),
                    authorize(request, app.project_id, "project.read"),
                ), require_source, run_id=run_id, cursors=cursors, cursor=cursor,
            )

        def require_original_actor(
            request: Request, connection: Connection, binding: WorkflowModelIdentity,
        ) -> None:
            authentication = trusted_request_identity(request)
            if authentication.principal_id != binding.authentication.principal_id:
                raise PermissionError("原调试只允许相同发起主体操作")
            if binding.scope is not None:
                store = identity.store
                if (
                    not isinstance(store, PostgresIdentityStore)
                    or authentication.session_digest is None
                ):
                    raise PermissionError("原调试需要当前会话范围")
                selected = store.read_scope_in_transaction(
                    connection, authentication.session_digest,
                )
                if selected is None or (selected.membership_id, selected.position_id) != (
                    binding.scope.membership_id, binding.scope.position_id,
                ):
                    raise PermissionError("当前任职与原调试不一致")

        @router.post(
            "/applications/{id}/debug-runs/{run_id}/resume", response_model=SchemaDebugView,
            operation_id="resumeSchemaDebugRun",
            openapi_extra={"x-permission": "application.debug"},
            response_model_exclude_unset=True,
        )
        def resume_schema_debug(request: Request, id: UUID, run_id: UUID) -> SchemaDebugView:
            context = authorize(request, id, "application.debug")
            app = drafts(request).debug_application(context, id, None)

            def require_source(connection: Connection, resource: UUID, action: str) -> None:
                authorize_in_transaction(request, connection, context, resource, action)

            def recover_authority(
                connection: Connection, fixed: WorkflowResumeProof, binding: WorkflowModelIdentity,
            ) -> TrustedExecutionContext:
                require_original_actor(request, connection, binding)
                model_context = None
                for original in fixed.authorities:
                    current = authorize_in_transaction(
                        request, connection, context, original.resource_id, original.action,
                    )
                    if (
                        current.initiator_id, current.executor_id, current.grant_id,
                        current.approval_ref, current.delegation_approval_ref,
                    ) != (
                        original.initiator_id, original.executor_id, original.grant_id,
                        original.approval_ref, original.delegation_approval_ref,
                    ):
                        raise PermissionError("原调试执行权限已经变化")
                    if current.action == "model.call":
                        model_context = current
                if model_context is None:
                    raise PermissionError("原调试缺少模型调用授权")
                return model_context

            return debug_service.resume_model(
                context, run_id, UUID(str(request.state.request_id)),
                debug_guard(
                    request, context, authorize(request, id, "application.read"),
                    authorize(request, app.project_id, "project.read"),
                ), require_source, recover_authority,
            )

        def workflow_call(
            request: Request, response: Response, application_id: UUID, run_id: UUID, call_id: UUID,
            query: tuple[str, str] | None = None,
        ) -> ModelCallView:
            context = authorize(request, application_id, "application.debug")
            app = drafts(request).debug_application(context, application_id, None)

            def require_source(connection: Connection, resource: UUID, action: str) -> None:
                authorize_in_transaction(request, connection, context, resource, action)

            def receipt_authority(
                connection: Connection, fixed: WorkflowResumeProof, binding: WorkflowModelIdentity,
            ) -> TrustedExecutionContext:
                require_original_actor(request, connection, binding)
                model = next((
                    source for source in fixed.authorities if source.action == "model.read"
                ), None)
                if model is None:
                    raise PermissionError("原调试缺少固定的模型资料授权")
                require_source(connection, model.resource_id, model.action)
                usage = authorize_in_transaction(
                    request, connection, context, context.organization_id, "usage.read",
                )
                if query is None:
                    return usage
                return authorize_in_transaction(
                    request, connection, context, model.resource_id, "usage_reconciliation.execute",
                )

            call = debug_service.original_model_call(
                context, run_id, call_id,
                debug_guard(
                    request, context, authorize(request, application_id, "application.read"),
                    authorize(request, app.project_id, "project.read"),
                ), require_source, receipt_authority, query=query,
            )
            response.headers["ETag"] = f'"{call.version}"'
            return call

        receipt_path = "/applications/{id}/debug-runs/{run_id}/calls/{call_id}/original-receipt"

        @router.get(
            receipt_path, response_model=ModelCallView, operation_id="getWorkflowModelCall",
            openapi_extra={"x-permission": "application.debug"},
        )
        def get_workflow_call(
            request: Request, response: Response, id: UUID, run_id: UUID, call_id: UUID,
        ) -> ModelCallView:
            return workflow_call(request, response, id, run_id, call_id)

        @router.post(
            receipt_path, response_model=ModelCallView, operation_id="reconcileWorkflowModelCall",
            openapi_extra={"x-permission": "application.debug"},
        )
        def reconcile_workflow_call(
            request: Request, response: Response, id: UUID, run_id: UUID, call_id: UUID,
            key: IdempotencyKey, expected: IfMatch = None,
        ) -> ModelCallView:
            if expected is None:
                raise ModelVersionRequired("原调用查询需要当前 If-Match 版本")
            return workflow_call(
                request, response, id, run_id, call_id, (str(_expected(expected)), key),
            )

    application.include_router(router)

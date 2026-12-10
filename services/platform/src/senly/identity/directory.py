from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, FastAPI, Query, Request, Response
from fastapi.responses import JSONResponse
from jsonschema.exceptions import ValidationError
from pydantic import BaseModel, JsonValue
from sqlalchemy import DateTime, MetaData, Table, and_, func, or_, select, text
from sqlalchemy import cast as sql_cast
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts import identity_models as models
from senly.contracts.core_models import SessionScope
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi, ResourceDefinition
from senly.contracts.signing import parameter_digest
from senly.identity.authorization import require_current_authorization, trusted_request_identity
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.scopes import scope_is_current
from senly.identity.service import IdentityService
from senly.runtime.cursors import CursorCodec, PageBinding
from senly.runtime.errors import CursorUnavailable

VIEW_MODELS: dict[str, type[BaseModel]] = {
    "organizations": models.OrganizationView,
    "identity-mappings": models.IdentityMappingView,
    "authorization-roles": models.AuthorizationRoleView,
    "service-identities": models.ServiceIdentityView,
    "workspaces": models.WorkspaceView,
    "resource-authorizations": models.ResourceAuthorizationView,
    "credential-references": models.CredentialReferenceView,
}
PAGE_MODELS: dict[str, type[BaseModel]] = {
    "organizations": models.OrganizationPage,
    "identity-mappings": models.IdentityMappingPage,
    "authorization-roles": models.AuthorizationRolePage,
    "service-identities": models.ServiceIdentityPage,
    "workspaces": models.WorkspacePage,
    "resource-authorizations": models.ResourceAuthorizationPage,
    "credential-references": models.CredentialReferencePage,
}
type Authorize = Callable[[Request, UUID, str], TrustedExecutionContext]
type CollectionAuthority = Callable[[Request, str], TrustedExecutionContext]
type CurrentScope = Callable[[Request], SessionScope]


class IdentityDirectory:
    def __init__(
        self,
        store: PostgresIdentityStore,
        authority: IdentityService,
        schemas: SchemaRegistry,
        catalog: ResourceApi,
    ) -> None:
        if authority.store is not store:
            raise ValueError("身份目录与当前授权必须使用同一身份存储")
        if {resource.name for resource in catalog.resources} != VIEW_MODELS.keys():
            raise ValueError("身份目录需要当前全部七类管理资源")
        catalog.verify_schemas(schemas)
        self.store = store
        self.authority = authority
        self.schemas = schemas
        self.resources = {resource.name: resource for resource in catalog.resources}
        metadata = MetaData(schema="identity")
        self.resource = Table("managed_resource", metadata, autoload_with=store.engine)
        self.revision = Table("managed_revision", metadata, autoload_with=store.engine)
        authority.organization_names = self.membership_names

    def membership_names(self, organizations: set[UUID]) -> dict[UUID, str]:
        resource = self.resource.c
        with self.store.transaction() as connection:
            rows = connection.execute(
                select(resource.resource_id, resource.payload["definition"]["name"].astext)
                .where(resource.environment_id == self.store.environment_id,
                       resource.organization_id == resource.resource_id,
                       resource.resource_kind == "organizations",
                       resource.resource_id.in_(organizations))
            )
            return {org_id: name for org_id, name in rows if name}

    def require_current(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        resource_id: UUID,
        action: str,
        *,
        authenticated_identity: AuthenticatedIdentity,
    ) -> None:
        require_current_authorization(
            connection,
            self.store,
            self.authority,
            context,
            resource_id,
            action,
            authenticated_identity=authenticated_identity,
        )

    def lock_directory_exclusive(
        self, connection: Connection, context: TrustedExecutionContext, kind: str
    ) -> None:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(context.organization_id)},
        )
        connection.execute(
            text("SELECT identity.lock_directory_exclusive(:environment,:organization,:kind)"),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "kind": kind,
            },
        )

    def list_authorized_directory(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource: ResourceDefinition,
        filters: dict[str, str],
        limit: int,
        page: PageBinding | None,
        authenticated_identity: AuthenticatedIdentity,
    ) -> tuple[list[RowMapping], int, datetime]:
        permission = resource.permission_prefix + ".read"
        with self.store.transaction() as connection:
            connection.execute(
                text("SELECT set_config('senly.organization_id',:organization,true)"),
                {"organization": str(context.organization_id)},
            )
            self.require_current(
                connection,
                context,
                context.organization_id,
                permission,
                authenticated_identity=authenticated_identity,
            )
            connection.execute(
                text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "kind": resource.name,
                },
            )
            if resource.name == "identity-mappings" and "region_ref" in filters:
                connection.execute(
                    text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "kind": "organizations",
                    },
                )
            self.require_current(
                connection,
                context,
                context.organization_id,
                permission,
                authenticated_identity=authenticated_identity,
            )
            record = self.authority.validate_current(
                authenticated_identity,
                lambda issuer, subject: self.store.read_identity_in_transaction(
                    connection, issuer, subject
                ),
                lambda issuer, token: self.store.is_token_revoked_in_transaction(
                    connection, issuer, token
                ),
                lambda digest: self.store.read_session_in_transaction(connection, digest),
            )
            if not scope_is_current(scope, record, datetime.now(UTC)):
                raise IdentityFailure(
                    403, "IDENTITY_DIRECTORY_SCOPE_DENIED", "当前目录范围已经失效"
                )
            if authenticated_identity.transport == "SESSION":
                digest = authenticated_identity.session_digest
                if (
                    digest is None
                    or self.store.read_scope_in_transaction(connection, digest) != scope
                ):
                    raise IdentityFailure(
                        403, "IDENTITY_DIRECTORY_SCOPE_DENIED", "当前目录范围已经变化"
                    )
            as_of = datetime.now(UTC) if page is None else page.as_of
            scan_page: PageBinding | None = None
            visible: list[RowMapping] = []
            while True:
                batch = self.list_rows_in_transaction(
                    connection, context, resource, filters, 100, as_of, scan_page
                )
                for row in batch[:100]:
                    decision = self.authority.check_authorization(
                        record,
                        AccessRequest(
                            environment_id=context.environment_id,
                            organization_id=context.organization_id,
                            resource_id=row["resource_id"],
                            action=permission,
                            purpose=context.purpose,
                            delegation_id=context.delegation_id,
                        ),
                        lambda issuer, subject: self.store.read_identity_in_transaction(
                            connection, issuer, subject
                        ),
                    )
                    if not isinstance(decision, IdentityFailure):
                        visible.append(row)
                if len(batch) <= 100:
                    break
                last = batch[99]
                scan_page = PageBinding(
                    kind="run_page",
                    principal_id=context.executor_id,
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    policy_version=context.policy_version,
                    filters_digest="directory-total",
                    created_at=last["created_at"],
                    run_id=last["resource_id"],
                    as_of=as_of,
                )
            total = len(visible)
            if page is not None:
                visible = [
                    row
                    for row in visible
                    if (row["created_at"], row["resource_id"]) < (page.created_at, page.run_id)
                ]
            return visible[: limit + 1], total, as_of

    def decode(self, resource: ResourceDefinition, payload: object) -> BaseModel:
        view = VIEW_MODELS[resource.name].model_validate(payload)
        self.schemas.validate_reference(resource.view_schema, view.model_dump(mode="json"))
        return view

    def get(
        self,
        context: TrustedExecutionContext,
        name: str,
        resource_id: UUID,
        *,
        authenticated_identity: AuthenticatedIdentity,
    ) -> BaseModel:
        resource = self.resources[name]
        with self.store.transaction() as connection:
            self.require_current(
                connection,
                context,
                resource_id,
                resource.permission_prefix + ".read",
                authenticated_identity=authenticated_identity,
            )
            row = (
                connection.execute(
                    select(self.resource.c.payload).where(
                        self.resource.c.environment_id == context.environment_id,
                        self.resource.c.organization_id == context.organization_id,
                        self.resource.c.resource_kind == name,
                        self.resource.c.resource_id == resource_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise IdentityFailure(
                    404, "IDENTITY_RESOURCE_UNAVAILABLE", "当前范围没有对应管理对象"
                )
            return self.decode(resource, row["payload"])

    def list_rows(
        self,
        context: TrustedExecutionContext,
        resource: ResourceDefinition,
        filters: dict[str, str],
        limit: int,
        as_of: datetime,
        page: PageBinding | None,
        *,
        authenticated_identity: AuthenticatedIdentity,
    ) -> list[RowMapping]:
        with self.store.transaction() as connection:
            self.require_current(
                connection,
                context,
                context.organization_id,
                resource.permission_prefix + ".read",
                authenticated_identity=authenticated_identity,
            )
            return self.list_rows_in_transaction(
                connection, context, resource, filters, limit, as_of, page
            )

    def list_rows_in_transaction(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        resource: ResourceDefinition,
        filters: dict[str, str],
        limit: int,
        as_of: datetime,
        page: PageBinding | None,
    ) -> list[RowMapping]:
        prior = self.revision.alias("prior")
        latest = (
            select(func.max(prior.c.version))
            .where(
                prior.c.environment_id == self.revision.c.environment_id,
                prior.c.organization_id == self.revision.c.organization_id,
                prior.c.resource_id == self.revision.c.resource_id,
                prior.c.created_at <= as_of,
            )
            .correlate(self.revision)
            .scalar_subquery()
        )
        statement = (
            select(
                self.revision.c.resource_id,
                self.revision.c.payload,
                self.resource.c.created_at,
            )
            .join(
                self.resource,
                and_(
                    self.resource.c.environment_id == self.revision.c.environment_id,
                    self.resource.c.organization_id == self.revision.c.organization_id,
                    self.resource.c.resource_id == self.revision.c.resource_id,
                ),
            )
            .where(
                self.revision.c.environment_id == context.environment_id,
                self.revision.c.organization_id == context.organization_id,
                self.resource.c.resource_kind == resource.name,
                self.revision.c.version == latest,
            )
        )
        payload = self.revision.c.payload
        definition = payload["definition"]
        membership = {
            key: value
            for key, value in filters.items()
            if resource.name == "identity-mappings" and key in {"organization_id", "position_id"}
        }
        if membership:
            statement = statement.where(definition["memberships"].contains([membership]))
        for name, value in filters.items():
            if name in membership:
                continue
            if name == "search":
                searchable = func.concat_ws(
                    " ",
                    definition["name"].astext,
                    definition["display_name"].astext,
                    definition["employee_id"].astext,
                    definition["external_subject"].astext,
                    definition["code"].astext,
                )
                statement = statement.where(func.strpos(func.lower(searchable), value.lower()) > 0)
            elif name in {"status", "state"}:
                statement = statement.where(payload[name].astext == value)
            elif name == "consumer_id":
                statement = statement.where(definition["consumer_ids"].contains([value]))
            elif name == "rotation_due_before":
                statement = statement.where(
                    sql_cast(payload["next_rotation_at"].astext, DateTime(timezone=True))
                    <= datetime.fromisoformat(value)
                )
            elif (
                name in {"subject_id", "resource_id"} and resource.name == "resource-authorizations"
            ):
                statement = statement.where(definition["boundary"][name].astext == value)
            elif name == "region_ref" and resource.name == "identity-mappings":
                statement = statement.where(
                    text(
                        "EXISTS (SELECT 1 FROM jsonb_array_elements("
                        "identity.managed_revision.payload->'definition'->'memberships') AS m "
                        "JOIN identity.managed_resource AS organization ON "
                        "organization.environment_id=identity.managed_revision.environment_id "
                        "AND organization.resource_id=(m->>'organization_id')::uuid "
                        "AND organization.resource_kind='organizations' "
                        "JOIN identity.managed_revision AS organization_revision ON "
                        "organization_revision.environment_id=organization.environment_id "
                        "AND organization_revision.organization_id=organization.organization_id "
                        "AND organization_revision.resource_id=organization.resource_id "
                        "AND organization_revision.version=(SELECT max(region_prior.version) "
                        "FROM identity.managed_revision AS region_prior WHERE "
                        "region_prior.environment_id=organization.environment_id "
                        "AND region_prior.organization_id=organization.organization_id "
                        "AND region_prior.resource_id=organization.resource_id "
                        "AND region_prior.created_at<=:directory_as_of) "
                        "WHERE organization_revision.payload->'definition'->>'region_ref'"
                        "=:region_ref)"
                    ).bindparams(region_ref=value, directory_as_of=as_of)
                )
            else:
                statement = statement.where(definition[name].astext == value)
        if page is not None:
            statement = statement.where(
                or_(
                    self.resource.c.created_at < page.created_at,
                    and_(
                        self.resource.c.created_at == page.created_at,
                        self.resource.c.resource_id < page.run_id,
                    ),
                )
            )
        statement = statement.order_by(
            self.resource.c.created_at.desc(), self.resource.c.resource_id.desc()
        ).limit(limit + 1)
        return list(connection.execute(statement).mappings())


def install_identity_directory(
    application: FastAPI,
    directory: IdentityDirectory,
    authorize: Authorize,
    collection_authority: CollectionAuthority,
    cursors: CursorCodec,
    current_scope: CurrentScope,
) -> None:
    router = APIRouter(prefix="/api/v1")

    async def error_response(
        request: Request, status: int, code: str, message: str
    ) -> JSONResponse:
        return JSONResponse(
            ErrorEnvelope(
                code=code,
                request_id=request.state.request_id,
                message=message,
                recovery_action=RecoveryAction.READ_CURRENT,
                retryable=False,
                related_refs=[],
            ).model_dump(mode="json"),
            status_code=status,
        )

    @application.exception_handler(ValidationError)
    async def invalid_query(request: Request, _error: ValidationError) -> JSONResponse:
        return await error_response(
            request, 422, "INVALID_IDENTITY_QUERY", "目录筛选不符合当前字段要求"
        )

    @application.exception_handler(CursorUnavailable)
    async def expired_cursor(request: Request, _error: CursorUnavailable) -> JSONResponse:
        return await error_response(
            request, 410, "IDENTITY_CURSOR_EXPIRED", "目录游标无效或已经到期"
        )

    @application.exception_handler(PermissionError)
    async def denied_cursor(request: Request, _error: PermissionError) -> JSONResponse:
        return await error_response(
            request, 403, "IDENTITY_CURSOR_DENIED", "目录游标与当前授权或筛选不符"
        )

    def register(resource: ResourceDefinition) -> None:
        permission = resource.permission_prefix + ".read"

        def listing(
            request: Request,
            cursor: str | None = None,
            limit: Annotated[int, Query(ge=1, le=100)] = 20,
        ) -> BaseModel:
            parameters = {parameter.name: parameter for parameter in resource.query_parameters}
            if set(request.query_params) - {"cursor", "limit", *parameters} or any(
                len(request.query_params.getlist(name)) != 1 for name in request.query_params
            ):
                raise IdentityFailure(422, "INVALID_IDENTITY_QUERY", "目录筛选包含未登记或重复字段")
            filters = {
                name: request.query_params[name]
                for name in parameters
                if name in request.query_params
            }
            for name, value in filters.items():
                directory.schemas.validate_reference(parameters[name].schema_ref, value)
            context = collection_authority(request, permission)
            scope = current_scope(request)
            if (
                scope.environment_id != context.environment_id
                or scope.organization_id != context.organization_id
                or scope.policy_version != context.policy_version
                or scope.purpose != context.purpose
                or not scope.selected_at <= datetime.now(UTC) < scope.expires_at
            ):
                raise IdentityFailure(
                    403, "IDENTITY_DIRECTORY_SCOPE_DENIED", "目录请求与当前选择不符"
                )
            filter_values: dict[str, JsonValue] = dict(filters)
            digest = parameter_digest(
                {
                    "resource": resource.name,
                    "filters": filter_values,
                    "limit": limit,
                    "purpose": context.purpose,
                    "grant_id": str(context.grant_id),
                    "session_scope": scope.model_dump(mode="json"),
                }
            )
            page = None if cursor is None else cursors.decode_page(cursor, context, digest)
            as_of = datetime.now(UTC) if page is None else page.as_of
            authenticated_identity = trusted_request_identity(request)
            total_count = None
            if resource.name in {"identity-mappings", "credential-references"}:
                rows, total_count, as_of = directory.list_authorized_directory(
                    context, scope, resource, filters, limit, page, authenticated_identity
                )
            else:
                rows = directory.list_rows(
                    context,
                    resource,
                    filters,
                    limit,
                    as_of,
                    page,
                    authenticated_identity=authenticated_identity,
                )
            items: list[BaseModel] = []
            for row in rows[:limit]:
                current = authorize(request, row["resource_id"], permission)
                directory.get(
                    current,
                    resource.name,
                    row["resource_id"],
                    authenticated_identity=authenticated_identity,
                )
                items.append(directory.decode(resource, row["payload"]))
            next_cursor = None
            if len(rows) > limit:
                last = rows[limit - 1]
                next_cursor = cursors.page(
                    context, digest, last["created_at"], last["resource_id"], as_of
                )
            page_result: dict[str, Any] = {
                "items": items,
                "next_cursor": next_cursor,
                "as_of": as_of,
            }
            if total_count is not None:
                page_result["total_count"] = str(total_count)
            result = PAGE_MODELS[resource.name].model_validate(page_result)
            directory.schemas.validate_reference(
                resource.page_schema, result.model_dump(mode="json")
            )
            return result

        def detail(request: Request, response: Response, id: UUID) -> BaseModel:
            context = authorize(request, id, permission)
            result = directory.get(
                context,
                resource.name,
                id,
                authenticated_identity=trusted_request_identity(request),
            )
            response.headers["ETag"] = '"' + str(result.model_dump()["version"]) + '"'
            return result

        router.add_api_route(
            "/" + resource.name,
            listing,
            methods=["GET"],
            response_model=PAGE_MODELS[resource.name],
            operation_id="list" + resource.plural,
            openapi_extra={
                "x-permission": permission,
                "security": [{"session": []}, {"delegatedToken": []}],
                "parameters": [
                    {
                        "name": parameter.name,
                        "in": "query",
                        "required": parameter.required,
                        "schema": {"$ref": parameter.schema_ref},
                    }
                    for parameter in resource.query_parameters
                ],
            },
            responses={
                code: {"model": ErrorEnvelope} for code in (400, 401, 403, 409, 410, 422, 503)
            },
        )
        router.add_api_route(
            "/" + resource.name + "/{id:uuid}",
            detail,
            methods=["GET"],
            response_model=VIEW_MODELS[resource.name],
            operation_id="get" + resource.singular,
            openapi_extra={
                "x-permission": permission,
                "security": [{"session": []}, {"delegatedToken": []}],
            },
            responses={
                code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)
            },
        )

    for resource in directory.resources.values():
        register(resource)
    application.include_router(router)

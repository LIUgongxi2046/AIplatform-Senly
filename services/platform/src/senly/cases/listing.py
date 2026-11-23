from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import JsonValue
from sqlalchemy import MetaData, Table, case, cast, func, literal, select, text, tuple_
from sqlalchemy.dialects.postgresql import JSONB

from senly.cases.reader import RESOURCES, CaseDetail, CaseReader
from senly.contracts.case_models import BusinessState, CasePage, HandoffPage, WorkItemPage
from senly.contracts.resource_api import ResourceApi
from senly.contracts.signing import parameter_digest
from senly.identity.application import bearer, session_cookie
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.runtime.cursors import CursorCodec

type CasePageResult = CasePage | WorkItemPage | HandoffPage
type CollectionAuthority = Callable[
    [Request, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]
PAGE_MODELS: dict[str, type[CasePageResult]] = {
    "cases": CasePage,
    "work-items": WorkItemPage,
    "handoffs": HandoffPage,
}
RESOURCE_KINDS = {"cases": "case", "work-items": "work_item", "handoffs": "handoff"}


class CaseLists:
    def __init__(self, reader: CaseReader, catalog: ResourceApi, cursors: CursorCodec) -> None:
        self.reader = reader
        self.resources = {resource.name: resource for resource in catalog.resources}
        if set(self.resources) != set(RESOURCES):
            raise ValueError("事项列表需要完整正式资源规范")
        reader.schemas.require_schema_references(
            [resource.page_schema for resource in catalog.resources]
        )
        self.cursors = cursors
        self.revision = Table(
            "resource_revision", MetaData(schema="cases"), autoload_with=reader.engine
        )

    def read(
        self,
        name: str,
        filters: dict[str, str],
        limit: int,
        cursor: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CasePageResult:
        if not 1 <= limit <= 100:
            raise IdentityFailure(422, "CASE_LIST_LIMIT_INVALID", "列表数量超出允许范围")
        resource = self.resources[name]
        parameters = {parameter.name: parameter for parameter in resource.query_parameters}
        if set(filters) - parameters.keys():
            raise IdentityFailure(422, "CASE_LIST_FILTER_INVALID", "事项筛选包含未登记字段")
        for field, value in filters.items():
            reference = parameters[field].schema_ref
            if not self.reader.schemas.is_valid_reference(reference, value):
                raise IdentityFailure(422, "CASE_LIST_FILTER_INVALID", "事项筛选不符合正式字段要求")
            if reference == "urn:senly:lld:shared:1.0.0#/$defs/UUID":
                filters[field] = str(UUID(value))
        reader = self.reader
        _, identifier, action, model, _ = RESOURCES[name]
        table = reader.tables[name]
        parent = reader.tables["cases"]
        with reader.engine.begin() as connection:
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
            require_current_authorization(
                connection,
                reader.store,
                reader.authority,
                context,
                context.organization_id,
                action,
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            scope = None
            if authenticated.transport == "SESSION":
                if authenticated.session_digest is None:
                    raise IdentityFailure(401, "SESSION_REQUIRED", "列表需要有效登录关联")
                scope = reader.store.read_scope_in_transaction(
                    connection, authenticated.session_digest
                )
                if scope is None or (
                    scope.environment_id != context.environment_id
                    or scope.organization_id != context.organization_id
                    or scope.policy_version != context.policy_version
                    or scope.purpose != context.purpose
                    or not scope.selected_at <= datetime.now(UTC) < scope.expires_at
                ):
                    raise IdentityFailure(
                        403, "CASE_LIST_SCOPE_REQUIRED", "事项列表需要当前有效范围"
                    )
            filter_values: dict[str, JsonValue] = dict(filters)
            digest = parameter_digest(
                {
                    "resource": name,
                    "filters": filter_values,
                    "limit": limit,
                    "purpose": context.purpose,
                    "grant_id": str(context.grant_id),
                    "scope": None if scope is None else scope.model_dump(mode="json"),
                }
            )
            scope_version = None if scope is None else scope.scope_version
            page = (
                None
                if cursor is None
                else self.cursors.decode_page(cursor, context, digest, scope_version)
            )
            as_of = datetime.now(UTC) if page is None else page.as_of
            historical = (
                select(self.revision.c.payload)
                .where(
                    self.revision.c.environment_id == context.environment_id,
                    self.revision.c.organization_id == context.organization_id,
                    self.revision.c.resource_kind == RESOURCE_KINDS[name],
                    self.revision.c.resource_id == table.c[identifier],
                    self.revision.c.recorded_at <= as_of,
                )
                .order_by(self.revision.c.version.desc())
                .limit(1)
                .correlate(table)
                .scalar_subquery()
            )
            payload = cast(
                case(
                    (table.c.updated_at <= as_of, func.to_jsonb(table.table_valued())),
                    else_=historical,
                ),
                JSONB,
            )
            statement = select(
                table.c[identifier].label("resource_id"),
                table.c.created_at,
                payload.label("payload"),
            ).where(
                table.c.environment_id == context.environment_id,
                table.c.organization_id == context.organization_id,
                table.c.created_at <= as_of,
            )
            grant = reader.store.grant
            now = datetime.now(UTC)
            visible = select(grant.c.resource_id).where(
                grant.c.environment_id == context.environment_id,
                grant.c.organization_id == context.organization_id,
                grant.c.principal_id == context.executor_id,
                grant.c.action == action,
                grant.c.purpose == context.purpose,
                grant.c.valid_from <= now,
                grant.c.valid_until > now,
                grant.c.revoked_at.is_(None),
            )
            statement = statement.where(table.c[identifier].in_(visible))
            if name == "cases":
                statement = statement.where(table.c.purpose == context.purpose)
            else:
                statement = statement.join(
                    parent,
                    (parent.c.environment_id == table.c.environment_id)
                    & (parent.c.organization_id == table.c.organization_id)
                    & (parent.c.case_id == table.c.case_id),
                ).where(parent.c.purpose == context.purpose)
            if connection.execute(statement.where(payload.is_(None)).limit(1)).first() is not None:
                raise IdentityFailure(
                    410, "CASE_LIST_SNAPSHOT_UNAVAILABLE", "原列表版本依据不可用，需要重新读取"
                )
            for field, value in filters.items():
                statement = statement.where(payload[field].astext == value)
            if page is not None:
                statement = statement.where(
                    tuple_(table.c.created_at, table.c[identifier])
                    > tuple_(literal(page.created_at), literal(page.run_id))
                )
            rows = (
                connection.execute(
                    statement.order_by(table.c.created_at, table.c[identifier]).limit(limit + 1)
                )
                .mappings()
                .all()
            )
            record = reader.store.read_identity_in_transaction(
                connection, authenticated.issuer, authenticated.subject, restricted_locks=True
            )
            if record is None:
                raise IdentityFailure(401, "IDENTITY_CHANGED", "当前身份关联已经变化")
            for row in rows:
                reader.authority.authorize_record(
                    record,
                    AccessRequest(
                        environment_id=context.environment_id,
                        organization_id=context.organization_id,
                        resource_id=row["resource_id"],
                        action=action,
                        purpose=context.purpose,
                        delegation_id=context.delegation_id,
                    ),
                    lambda issuer, subject: reader.store.read_identity_in_transaction(
                        connection, issuer, subject, restricted_locks=True
                    ),
                )
            items: list[CaseDetail] = []
            for row in rows[:limit]:
                document = {
                    field: row["payload"][field]
                    for field in model.model_fields
                    if field != "run_ids"
                }
                document["version"] = str(document["version"])
                if name == "cases":
                    state = document["business_state"]
                    document["business_state"] = {
                        field: state.get(field) for field in BusinessState.model_fields
                    }
                    document["run_ids"] = list(
                        connection.execute(
                            select(reader.runs.c.run_id)
                            .where(
                                reader.runs.c.environment_id == context.environment_id,
                                reader.runs.c.organization_id == context.organization_id,
                                reader.runs.c.case_id == row["resource_id"],
                                reader.runs.c.created_at <= as_of,
                            )
                            .order_by(reader.runs.c.created_at, reader.runs.c.run_id)
                        ).scalars()
                    )
                view = model.model_validate(document)
                items.append(
                    view.model_copy(
                        update={
                            field: value.astimezone(UTC)
                            for field, value in view.model_dump().items()
                            if isinstance(value, datetime)
                        }
                    )
                )
            next_cursor = None
            if len(rows) > limit:
                last = rows[limit - 1]
                next_cursor = self.cursors.page(
                    context, digest, last["created_at"], last["resource_id"], as_of, scope_version
                )
            result = PAGE_MODELS[name].model_validate(
                {"items": items, "next_cursor": next_cursor, "as_of": as_of}
            )
            reader.schemas.validate_reference(resource.page_schema, result.model_dump(mode="json"))
            return result


def install_case_lists(
    application: FastAPI, service: CaseLists, authorize: CollectionAuthority
) -> None:
    router = APIRouter()

    def endpoint(name: str) -> Callable[..., CasePageResult]:
        def listing(
            request: Request,
            credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
            _session_cookie: Annotated[str | None, Depends(session_cookie)],
            cursor: str | None = None,
            limit: Annotated[int, Query(ge=1, le=100)] = 20,
        ) -> CasePageResult:
            fields = {parameter.name for parameter in service.resources[name].query_parameters}
            if set(request.query_params) - {"cursor", "limit", *fields} or any(
                len(request.query_params.getlist(field)) != 1 for field in request.query_params
            ):
                raise IdentityFailure(
                    422, "CASE_LIST_FILTER_INVALID", "事项筛选包含未登记或重复字段"
                )
            authenticated, context = authorize(request, RESOURCES[name][2], credentials)
            return service.read(
                name,
                {
                    field: request.query_params[field]
                    for field in fields
                    if field in request.query_params
                },
                limit,
                cursor,
                authenticated,
                context,
            )

        return listing

    for name, model in PAGE_MODELS.items():
        router.add_api_route(
            "/api/v1/" + name,
            endpoint(name),
            methods=["GET"],
            response_model=model,
            operation_id="list" + service.resources[name].plural,
            openapi_extra={"x-permission": RESOURCES[name][2]},
        )
    application.include_router(router)

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import MetaData, Table, select, text
from sqlalchemy.engine import Engine

from senly.contracts.case_models import BusinessState, CaseView, HandoffView, WorkItemView
from senly.contracts.registry import SchemaRegistry
from senly.identity.application import bearer, session_cookie
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService

type CaseDetail = CaseView | WorkItemView | HandoffView
RESOURCES: dict[str, tuple[str, str, str, type[CaseDetail], str]] = {
    "cases": ("business_case", "case_id", "case.read", CaseView, "getCase"),
    "work-items": ("work_item", "work_item_id", "work_item.read", WorkItemView, "getWorkItem"),
    "handoffs": ("handoff", "handoff_id", "handoff.read", HandoffView, "getHandoff"),
}
type ReadAuthority = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]


class CaseReader:
    def __init__(
        self,
        engine: Engine,
        store: PostgresIdentityStore,
        authority: IdentityService,
        schemas: SchemaRegistry,
    ) -> None:
        if authority.store is not store:
            raise ValueError("事项读取与授权需要相同身份存储")
        for name in ("drivername", "host", "port", "database", "query"):
            if getattr(engine.url, name) != getattr(store.engine.url, name):
                raise ValueError("事项读取与身份存储需要相同数据库实例")
        with engine.connect() as connection:
            role = connection.execute(
                text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
            ).one()
            if role.rolsuper or role.rolbypassrls:
                raise PermissionError("事项读取需要受限PostgreSQL身份")
        schemas.require_schema_references(
            ["urn:senly:lld:cases:1.0.0#/$defs/" + item[3].__name__ for item in RESOURCES.values()]
        )
        self.engine = engine
        self.store = store
        self.authority = authority
        self.schemas = schemas
        metadata = MetaData(schema="cases")
        self.tables = {
            name: Table(definition[0], metadata, autoload_with=engine)
            for name, definition in RESOURCES.items()
        }
        self.runs = Table("case_run", metadata, autoload_with=engine)

    def get(
        self,
        name: str,
        resource_id: UUID,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseDetail:
        _, key, action, model, _ = RESOURCES[name]
        table = self.tables[name]
        with self.engine.begin() as connection:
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
                self.store,
                self.authority,
                context,
                resource_id,
                action,
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            row = (
                connection.execute(
                    select(table).where(
                        table.c.environment_id == context.environment_id,
                        table.c.organization_id == context.organization_id,
                        table.c[key] == resource_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise IdentityFailure(404, "CASE_RESOURCE_UNAVAILABLE", "当前范围没有对应事项记录")
            document = {
                field: row[field].astimezone(UTC)
                if isinstance(row[field], datetime)
                else row[field]
                for field in model.model_fields
                if field != "run_ids"
            }
            if name == "cases":
                state = row["business_state"]
                document["business_state"] = {
                    field: state.get(field) for field in BusinessState.model_fields
                }
            document["version"] = str(row["version"])
            if name == "cases":
                document["run_ids"] = list(
                    connection.execute(
                        select(self.runs.c.run_id)
                        .where(
                            self.runs.c.environment_id == context.environment_id,
                            self.runs.c.organization_id == context.organization_id,
                            self.runs.c.case_id == resource_id,
                        )
                        .order_by(self.runs.c.created_at, self.runs.c.run_id)
                    ).scalars()
                )
            result = model.model_validate(document)
            self.schemas.validate_reference(
                "urn:senly:lld:cases:1.0.0#/$defs/" + model.__name__,
                result.model_dump(mode="json"),
            )
            return result


def install_case_reads(application: FastAPI, reader: CaseReader, authorize: ReadAuthority) -> None:
    router = APIRouter()

    def endpoint(name: str) -> Callable[..., CaseDetail]:
        action = RESOURCES[name][2]

        def read(
            id: UUID,
            request: Request,
            response: Response,
            credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
            _session_cookie: Annotated[str | None, Depends(session_cookie)],
        ) -> CaseDetail:
            authenticated, context = authorize(request, id, action, credentials)
            result = reader.get(name, id, authenticated, context)
            response.headers["ETag"] = '"' + result.version + '"'
            return result

        return read

    for name, definition in RESOURCES.items():
        router.add_api_route(
            "/api/v1/" + name + "/{id}",
            endpoint(name),
            methods=["GET"],
            response_model=definition[3],
            operation_id=definition[4],
            openapi_extra={"x-permission": definition[2]},
        )
    application.include_router(router)

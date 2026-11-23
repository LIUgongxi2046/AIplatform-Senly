from collections.abc import Callable
from uuid import UUID

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.core_models import SessionScope
from senly.identity.authorization import require_current_authorization, trusted_request_identity
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.model_gateway.export_worker import export_checksum
from senly.model_gateway.registry import ModelRegistry
from senly.runtime.authority import RuntimeSourceAccess, RuntimeSourceResult
from senly.runtime.results import RunScope, set_scope


class ModelExportRunAuthority:
    def __init__(
        self,
        engine: Engine,
        registry: ModelRegistry,
        identity: IdentityService,
        scope: Callable[[Request], SessionScope | None],
        collection: Callable[[Request, str], TrustedExecutionContext],
        guard: Callable[[Request, Connection, list[UUID], str], list[UUID]],
    ) -> None:
        self.engine = engine
        self.registry = registry
        self.identity = identity
        self.scope = scope
        self.collection = collection
        self.guard = guard

    def _find(
        self, connection: Connection, context: TrustedExecutionContext | SessionScope, run_id: UUID
    ):
        set_scope(connection, RunScope(context.environment_id, context.organization_id, run_id))
        return (
            connection.execute(
                text(
                    "SELECT b.export_id,b.run_id,b.step_id,b.job_id,a.principal_id,a.purpose "
                    "FROM model_gateway.export_binding b JOIN model_gateway.export_authority a "
                    "USING(environment_id,organization_id,export_id,run_id,step_id,job_id) "
                    "JOIN model_gateway.export_job j "
                    "USING(environment_id,organization_id,export_id,run_id,job_id) "
                    "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                    "WHERE b.environment_id=:environment AND b.organization_id=:organization "
                    "AND b.run_id=:run AND j.principal_id=a.principal_id "
                    "AND r.initiator_id=a.principal_id AND j.purpose=a.purpose"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "run": run_id,
                },
            )
            .mappings()
            .one_or_none()
        )

    def _access(
        self,
        request: Request,
        context: TrustedExecutionContext,
        run_id: UUID,
        action: str,
        export_id: UUID,
    ) -> RuntimeSourceAccess:
        original_scope = self.scope(request)
        if original_scope is None:
            raise PermissionError("模型导出需要当前会话范围")

        def revalidate(connection: Connection) -> None:
            selected = self.scope(request)
            authenticated = trusted_request_identity(request)
            if (
                selected is None
                or selected != original_scope
                or selected.environment_id != context.environment_id
                or selected.organization_id != context.organization_id
                or selected.purpose != context.purpose
                or authenticated.principal_id != context.executor_id
            ):
                raise PermissionError("当前身份或范围已经变化")
            if not isinstance(self.identity.store, PostgresIdentityStore):
                raise TypeError("模型导出来源需要持久身份存储")
            require_current_authorization(
                connection,
                self.identity.store,
                self.identity,
                context,
                context.organization_id,
                "model.export",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            row = self._find(connection, context, run_id)
            if row is None or row["export_id"] != export_id:
                raise PermissionError("模型导出原任务绑定已经失效")
            if row["principal_id"] != context.executor_id or row["purpose"] != context.purpose:
                raise PermissionError("当前主体不能访问模型导出原任务")
            export = self.registry.export_row_in_transaction(connection, context, export_id)

            def scope_guard(conn: Connection, ids: list[UUID], operation: str) -> list[UUID]:
                return self.guard(request, conn, ids, operation)

            self.registry.authorize_export_in_transaction(
                connection, context, export, [], scope_guard
            )

        derived = context.model_copy(update={"resource_id": run_id, "action": action})
        return RuntimeSourceAccess(derived, revalidate)

    def authorize(
        self,
        request: Request,
        run_id: UUID,
        action: str,
        *,
        scope_hint: TrustedExecutionContext | None = None,
    ) -> RuntimeSourceAccess | None:
        if action not in {"run.read", "run.cancel"}:
            return None
        selected = scope_hint if scope_hint is not None else self.scope(request)
        if selected is None:
            return None
        with self.engine.begin() as connection:
            row = self._find(connection, selected, run_id)
            if row is None:
                return None
            context = self.collection(request, "model.export")
            access = self._access(request, context, run_id, action, row["export_id"])
            access.revalidate(connection)
            return access

    def result_access(
        self,
        request: Request,
        connection: Connection,
        result_ref: UUID,
        *,
        scope_hint: TrustedExecutionContext | None = None,
    ) -> RuntimeSourceResult | None:
        selected = scope_hint if scope_hint is not None else self.scope(request)
        if selected is None:
            return None
        self.registry.set_scope(connection, selected.environment_id, selected.organization_id)
        row = (
            connection.execute(
                text(
                    "SELECT b.run_id,b.export_id FROM model_gateway.export_binding b "
                    "JOIN model_gateway.export_job j "
                    "USING(environment_id,organization_id,export_id,run_id,job_id) "
                    "JOIN runtime.result r ON r.environment_id=b.environment_id "
                    "AND r.organization_id=b.organization_id AND r.run_id=b.run_id "
                    "AND r.object_id=b.step_id AND r.result_ref::text=j.result_ref "
                    "WHERE b.environment_id=:environment AND b.organization_id=:organization "
                    "AND r.result_ref=:result"
                ),
                {
                    "environment": selected.environment_id,
                    "organization": selected.organization_id,
                    "result": result_ref,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        context = self.collection(request, "model.export")
        access = self._access(request, context, row["run_id"], "run.read", row["export_id"])
        access.revalidate(connection)
        export = self.registry.export_row_in_transaction(connection, context, row["export_id"])
        content = self.registry.export_content_in_transaction(connection, context, export)
        if export_checksum(content) != export["checksum"]:
            raise ValueError("导出内容与登记校验和不一致")
        if self.registry.results is None:
            raise ValueError("模型导出缺少结果存储")
        result = self.registry.results.read(
            connection,
            RunScope(context.environment_id, context.organization_id, row["run_id"]),
            result_ref,
        )
        return RuntimeSourceResult(access, result)

    def list_runs(self, request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]:
        selected = self.scope(request)
        if selected is None:
            return None, []
        authenticated = trusted_request_identity(request)
        record = self.identity.read_current(authenticated)
        decision = self.identity.check_authorization(
            record,
            AccessRequest(
                environment_id=selected.environment_id,
                organization_id=selected.organization_id,
                resource_id=selected.organization_id,
                action="model.export",
                purpose=selected.purpose,
            ),
            self.identity.store.read_identity,
        )
        if isinstance(decision, IdentityFailure):
            return None, []
        context = self.collection(request, "model.export")
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, context.environment_id, context.organization_id)
            rows = (
                connection.execute(
                    text(
                        "SELECT run_id FROM model_gateway.export_authority "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND principal_id=:principal AND purpose=:purpose"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "principal": context.executor_id,
                        "purpose": context.purpose,
                    },
                )
                .scalars()
                .all()
            )
            valid: list[UUID] = []
            for run_id in rows:
                row = self._find(connection, context, run_id)
                if row is None:
                    raise ValueError("模型导出原任务缺少完整绑定")
                export = self.registry.export_row_in_transaction(
                    connection, context, row["export_id"]
                )
                model_ids = [UUID(str(item["model_id"])) for item in export["models"]]
                if not set(model_ids) <= set(
                    self.guard(request, connection, model_ids, "model.read")
                ):
                    continue
                self._access(request, context, run_id, "run.read", row["export_id"]).revalidate(
                    connection
                )
                valid.append(run_id)
            if not valid:
                return None, []
            return context.model_copy(update={"resource_id": valid[0], "action": "run.read"}), valid

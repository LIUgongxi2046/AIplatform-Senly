from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel
from sqlalchemy import MetaData, Table, func, or_, select, text
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.governance_models import IntegrityState, Outcome
from senly.contracts.governance_upgrade_models import (
    EmergencyDisableRequest,
    PluginInstallation,
    PluginInstallationState,
    PluginInstallRequest,
    Scope1,
)
from senly.contracts.versions import require_version_match
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.plugins.packages import (
    PluginPackages,
    failure,
    scoped,
    scoped_transaction,
    set_plugin_scope,
)


class CircuitReceipt(BaseModel):
    receipt_id: UUID
    scope: Scope1
    actor_id: UUID
    reason: str
    audit_event_id: UUID
    disabled_at: AwareDatetime


class InstallationDirectory(BaseModel):
    circuit_version: str
    receipt: CircuitReceipt | None
    installations: list[PluginInstallation]


class OrganizationDisableImpact(BaseModel):
    organization_id: UUID
    organization_name: str | None
    active_installation_count: int
    counted_at: AwareDatetime
    circuit_version: str
    receipt: CircuitReceipt | None


class PluginRunPin(BaseModel, frozen=True, extra="forbid"):
    environment_id: UUID
    organization_id: UUID
    run_id: UUID
    installation_id: UUID
    plugin_id: UUID
    plugin_version: str
    manifest_digest: str


type RetentionPolicy = Callable[[Connection, TrustedExecutionContext], UUID]


class PluginInstallations:
    def __init__(self, packages: PluginPackages, audit: AuditStore,
                 retention: RetentionPolicy) -> None:
        self.packages = packages
        self.engine = packages.engine
        self.audit = audit
        self.retention = retention
        self.installations = self.table("plugins", "plugin_installation")
        self.receipts = self.table("plugins", "emergency_disable_receipt")
        self.outbox = self.table("runtime", "outbox")

    def table(self, schema: str, name: str) -> Table:
        return Table(name, MetaData(), schema=schema, autoload_with=self.engine, resolve_fks=False)

    @staticmethod
    def lock_circuit(connection: Connection, context: TrustedExecutionContext) -> None:
        connection.execute(select(func.pg_advisory_xact_lock(
            func.hashtextextended(f"plugins:circuit:{context.environment_id}", 0),
        )))

    @contextmanager
    def hold_circuit(self, context: TrustedExecutionContext) -> Iterator[Connection]:
        key = f"plugins:circuit:{context.environment_id}"
        with self.engine.connect() as gate:
            entered = False
            try:
                with gate.begin():
                    entered = gate.scalar(select(func.pg_try_advisory_lock_shared(
                        func.hashtextextended(key, 0),
                    )))
                    if not entered:
                        raise failure(409, "PLUGIN_CIRCUIT_UPDATING", "插件运行状态正在变更")
                yield gate
            finally:
                if entered:
                    with gate.begin():
                        gate.scalar(select(func.pg_advisory_unlock_shared(
                            func.hashtextextended(key, 0),
                        )))

    @contextmanager
    def hold_outbound(self, context: TrustedExecutionContext, installation_id: UUID,
                      version: str) -> Iterator[None]:
        with self.hold_circuit(context) as gate:
            with gate.begin():
                set_plugin_scope(gate, context)
                self.require_active(gate, context, installation_id, version)
            yield

    def receipt(self, connection: Connection,
                context: TrustedExecutionContext) -> RowMapping | None:
        table = self.receipts
        return connection.execute(select(table).where(
            table.c.environment_id == context.environment_id,
            or_(table.c.scope == "GLOBAL",
                table.c.target_organization_id == context.organization_id),
        ).order_by((table.c.scope == "GLOBAL").desc(), table.c.disabled_at.desc()).limit(1)
        ).mappings().one_or_none()

    @staticmethod
    def circuit_version(receipt: RowMapping | None) -> str:
        if receipt is None:
            return "1"
        return "3" if receipt["scope"] == "GLOBAL" else "2"

    @staticmethod
    def view(row: RowMapping, disabled: bool = False) -> PluginInstallation:
        data = {field: row[field] for field in PluginInstallation.model_fields}
        data["version"] = str(row["version"])
        if disabled and row["state"] != "Uninstalled":
            data["state"] = "EmergencyDisabled"
        return PluginInstallation.model_validate(data)

    def list(self, context: TrustedExecutionContext) -> InstallationDirectory:
        with scoped_transaction(self.engine, context) as connection:
            receipt = self.receipt(connection, context)
            rows = connection.execute(select(self.installations).where(
                *scoped(self.installations, context),
            ).order_by(self.installations.c.updated_at.desc())).mappings()
            return InstallationDirectory(
                circuit_version=self.circuit_version(receipt),
                receipt=CircuitReceipt.model_validate(dict(receipt)) if receipt else None,
                installations=[self.view(row, receipt is not None) for row in rows],
            )

    def organization_impact(
        self, context: TrustedExecutionContext, *, organization_name: str | None = None,
    ) -> OrganizationDisableImpact:
        with scoped_transaction(self.engine, context) as connection:
            receipt = self.receipt(connection, context)
            count = connection.scalar(
                select(func.count()).select_from(self.installations).where(
                    *scoped(self.installations, context),
                    self.installations.c.state == PluginInstallationState.Active.value,
                )
            )
            return OrganizationDisableImpact(
                organization_id=context.organization_id,
                organization_name=organization_name,
                active_installation_count=int(count or 0),
                counted_at=datetime.now(UTC),
                circuit_version=self.circuit_version(receipt),
                receipt=CircuitReceipt.model_validate(dict(receipt)) if receipt else None,
            )

    def install(self, context: TrustedExecutionContext, body: PluginInstallRequest,
                positions: frozenset[UUID]) -> PluginInstallation:
        if body.target_organization_id != context.organization_id:
            raise failure(403, "PLUGIN_TARGET_DENIED", "当前授权不包含目标组织")
        with scoped_transaction(self.engine, context) as connection:
            self.lock_circuit(connection, context)
            if self.receipt(connection, context) is not None:
                raise failure(403, "PLUGIN_EMERGENCY_DISABLED", "当前范围已紧急停用")
            package = self.packages.lookup(connection, context, body.plugin_id, lock=True)
            if package["status"] != "Published":
                raise failure(422, "PLUGIN_NOT_PUBLISHED", "仅可安装已签核上架的插件")
            if package["visibility_scope"] == "ROLE_SCOPED" and not positions.intersection(
                UUID(value) for value in package["manifest_json"]["position_ids"]
            ):
                raise failure(403, "PLUGIN_POSITION_DENIED", "当前岗位没有该插件安装权限")
            manifest = self.packages.verify(connection, context, package)
            relation = self.installations
            match = connection.execute(select(relation).where(
                *scoped(relation, context), relation.c.plugin_id == body.plugin_id,
                relation.c.state != "Uninstalled",
            )).mappings().one_or_none()
            if match is not None:
                if match["canary_pct"] != body.canary_pct or match["state"] != "Active":
                    raise failure(409, "PLUGIN_INSTALLATION_EXISTS", "当前组织已有安装记录")
                return self.view(match)
            row = connection.execute(relation.insert().values(
                environment_id=context.environment_id, organization_id=context.organization_id,
                installation_id=uuid4(), plugin_id=body.plugin_id, plugin_version=manifest.version,
                canary_pct=body.canary_pct, state="Active",
            ).returning(relation)).mappings().one()
            return self.view(row)

    def change_canary(self, context: TrustedExecutionContext, key: UUID, version: str,
                      percentage: int) -> PluginInstallation:
        with scoped_transaction(self.engine, context) as connection:
            self.lock_circuit(connection, context)
            self.require_active(connection, context, key, version)
            table = self.installations
            row = connection.execute(table.update().where(
                *scoped(table, context), table.c.installation_id == key,
            ).values(canary_pct=percentage, version=table.c.version + 1,
                     updated_at=func.now()).returning(table)).mappings().one()
            return self.view(row)

    def bind_application(
        self, context: TrustedExecutionContext, key: UUID, version: str, application_id: UUID,
    ) -> PluginInstallation:
        with scoped_transaction(self.engine, context) as connection:
            self.lock_circuit(connection, context)
            self.require_active(connection, context, key, version)
            relation = self.installations
            row = connection.execute(relation.update().where(
                *scoped(relation, context), relation.c.installation_id == key,
            ).values(
                application_id=application_id, version=relation.c.version + 1,
                updated_at=func.now(),
            ).returning(relation)).mappings().one()
            return self.view(row)

    def application_installations(
        self, context: TrustedExecutionContext, application_id: UUID,
    ) -> tuple[UUID, ...]:
        relation = self.installations
        with scoped_transaction(self.engine, context) as connection:
            return tuple(connection.scalars(select(relation.c.installation_id).where(
                *scoped(relation, context), relation.c.application_id == application_id,
            ).order_by(relation.c.installation_id)))

    def switch_version(
        self, context: TrustedExecutionContext, key: UUID, version: str,
        target_plugin_id: UUID | None,
    ) -> PluginInstallation:
        with scoped_transaction(self.engine, context) as connection:
            self.lock_circuit(connection, context)
            current = self.require_active(connection, context, key, version)
            current_package = self.packages.lookup(connection, context, current.plugin_id)
            packages = self.packages.packages
            query = select(packages).where(
                *scoped(packages, context), packages.c.status == "Published",
                packages.c.plugin_code == current_package["plugin_code"],
                packages.c.plugin_id != current.plugin_id,
            )
            if target_plugin_id is None:
                if current.rollback_version is None:
                    raise failure(409, "PLUGIN_ROLLBACK_UNAVAILABLE", "当前安装没有可回滚的修订")
                query = query.where(packages.c.plugin_version == current.rollback_version)
            else:
                query = query.where(packages.c.plugin_id == target_plugin_id)
            target = connection.execute(query.with_for_update()).mappings().one_or_none()
            if target is None:
                raise failure(409, "PLUGIN_REVISION_UNAVAILABLE", "目标插件修订没有上架")
            self.packages.verify(connection, context, target)
            if target["manifest_json"]["manifest"]["mcp_tool_refs"]:
                raise failure(409, "PLUGIN_MCP_BASELINE_REQUIRED", "此修订需要独立审核的 MCP 基线")
            if target["visibility_scope"] != current_package["visibility_scope"] or (
                target["manifest_json"]["position_ids"]
                != current_package["manifest_json"]["position_ids"]
            ):
                raise failure(409, "PLUGIN_VISIBILITY_CHANGED", "目标修订的可见权限需要重新安装")
            relation = self.installations
            row = connection.execute(relation.update().where(
                *scoped(relation, context), relation.c.installation_id == key,
            ).values(
                plugin_id=target["plugin_id"], plugin_version=target["plugin_version"],
                rollback_version=current.plugin_version, credential_binding_id=None,
                version=relation.c.version + 1, updated_at=func.now(),
            ).returning(relation)).mappings().one()
            connection.execute(text("SELECT pg_notify('senly_gov_invalidation', :key)"),
                               {"key": str(key)})
            return self.view(row)

    def require_active(self, connection: Connection, context: TrustedExecutionContext, key: UUID,
                       version: str | None = None) -> PluginInstallation:
        if self.receipt(connection, context) is not None:
            raise failure(403, "PLUGIN_EMERGENCY_DISABLED", "当前范围已紧急停用")
        table = self.installations
        row = connection.execute(select(table).where(
            *scoped(table, context), table.c.installation_id == key,
        )).mappings().one_or_none()
        if row is None or row["state"] != PluginInstallationState.Active.value:
            raise failure(403, "PLUGIN_INSTALLATION_INACTIVE", "当前范围没有生效的插件安装")
        if version is not None:
            require_version_match(version, row["version"])
        return self.view(row)

    def pin_run(self, context: TrustedExecutionContext, installation_id: UUID,
                run_id: UUID, position_ids: frozenset[UUID], *,
                connection: Connection | None = None) -> PluginRunPin:
        with scoped_transaction(self.engine, context) if connection is None else nullcontext(
            connection,
        ) as scoped_connection:
            installation = self.require_active(scoped_connection, context, installation_id)
            package = self.packages.lookup(scoped_connection, context, installation.plugin_id)
            if (package["status"] != "Published" or
                    package["plugin_version"] != installation.plugin_version):
                raise failure(403, "PLUGIN_REVISION_INACTIVE", "当前插件修订未生效")
            if package["visibility_scope"] == "ROLE_SCOPED" and not position_ids.intersection(
                UUID(value) for value in package["manifest_json"]["position_ids"]
            ):
                raise failure(403, "PLUGIN_POSITION_DENIED", "当前岗位没有该插件使用权限")
            self.packages.verify(scoped_connection, context, package)
            return PluginRunPin(
                environment_id=context.environment_id, organization_id=context.organization_id,
                run_id=run_id, installation_id=installation_id, plugin_id=installation.plugin_id,
                plugin_version=installation.plugin_version,
                manifest_digest=package["rfc8785_digest"],
            )

    def check_pin(self, context: TrustedExecutionContext, pin: PluginRunPin, run_id: UUID,
                  position_ids: frozenset[UUID], *, connection: Connection | None = None) -> None:
        if (pin.environment_id, pin.organization_id, pin.run_id) != (
            context.environment_id, context.organization_id, run_id,
        ):
            raise failure(403, "PLUGIN_PIN_SCOPE_DENIED", "插件清单不属于当前运行范围")
        if self.pin_run(context, pin.installation_id, run_id, position_ids,
                        connection=connection) != pin:
            raise failure(403, "PLUGIN_PIN_CHANGED", "当前安装与运行锁定修订不一致")

    def disable(self, context: TrustedExecutionContext, body: EmergencyDisableRequest,
                if_match: str) -> CircuitReceipt:
        require_version_match(if_match, body.expected_version)
        with scoped_transaction(self.engine, context) as connection:
            self.lock_circuit(connection, context)
            previous = self.receipt(connection, context)
            require_version_match(if_match, self.circuit_version(previous))
            if previous is not None and (
                previous["scope"] == "GLOBAL" or body.scope is Scope1.ORGANIZATION
            ):
                raise failure(409, "PLUGIN_CIRCUIT_ALREADY_DISABLED", "当前范围已经停用")
            now, key, event = datetime.now(UTC), uuid4(), uuid4()
            target = context.organization_id if body.scope is Scope1.ORGANIZATION else None
            new_version = 3 if target is None else 2
            self.audit.append(connection, context, AuditEventDraft(
                event_id=event, resource_id=context.resource_id,
                event_type="plugin.emergency_disabled", run_id=None, step_id=None, trace_id=None,
                span_id=None, parent_span_id=None, occurred_at=now,
                object_ref=f"plugin-circuit:{context.environment_id}:{body.scope.value}",
                object_version=str(new_version), outcome=Outcome.Succeeded, evidence_refs=[],
                retention_policy_id=self.retention(connection, context), correction_of=None,
                correction_reason=None, integrity_state=IntegrityState.Complete,
            ))
            connection.execute(self.receipts.insert().values(
                environment_id=context.environment_id, receipt_id=key, scope=body.scope.value,
                target_organization_id=target, actor_id=context.executor_id,
                audit_organization_id=context.organization_id, audit_event_id=event,
                reason=body.reason.strip(), disabled_at=now,
            ))
            connection.execute(self.outbox.insert().values(
                event_id=event, environment_id=context.environment_id,
                organization_id=context.organization_id, aggregate_id=key,
                aggregate_version=new_version, event_type="plugin.emergency_disabled",
                schema_version="1.0.0", payload_ref=key, created_at=now,
            ))
            connection.execute(text("SELECT pg_notify('senly_gov_invalidation', :receipt)"),
                               {"receipt": str(key)})
            return CircuitReceipt(receipt_id=key, scope=body.scope, actor_id=context.executor_id,
                                  reason=body.reason.strip(), audit_event_id=event, disabled_at=now)

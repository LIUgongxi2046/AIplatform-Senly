import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.governance_upgrade_models import ChangeType, Diff, DriftKind, McpDriftRecord
from senly.contracts.signing import parameter_digest
from senly.contracts.versions import require_version_match
from senly.identity.models import TrustedExecutionContext
from senly.plugins.installations import PluginInstallations
from senly.plugins.packages import failure, scoped, scoped_transaction
from senly.plugins.security import (
    DiscoverySnapshot,
    SnapshotDifference,
    compare_snapshots,
    scan_tool_declarations,
)
from senly.tooling.store import mcp_service
from senly.tooling.transport import ToolingFailure


class McpDrifts:
    def __init__(self, installs: PluginInstallations) -> None:
        self.installs = installs
        self.table = installs.table("plugins", "mcp_drift_record")

    @property
    def baselines(self):
        return self.installs.table("plugins", "mcp_reviewed_baseline")

    @staticmethod
    def view(row: RowMapping) -> McpDriftRecord:
        data = {key: row[key] for key in McpDriftRecord.model_fields if key != "diffs"}
        return McpDriftRecord.model_validate(data | {"diffs": row["diffs_json"]})

    def list(self, context: TrustedExecutionContext, *,
             installation_id: UUID | None = None) -> list[McpDriftRecord]:
        filters = [*scoped(self.table, context)]
        if installation_id is not None:
            filters.append(self.table.c.installation_id == installation_id)
        with scoped_transaction(self.installs.engine, context) as connection:
            rows = connection.execute(select(self.table).where(*filters)
                                      .order_by(self.table.c.detected_at.desc())).mappings()
            return [self.view(row) for row in rows]

    def baseline(self, context: TrustedExecutionContext, service_id: UUID) -> RowMapping | None:
        table = self.baselines
        with scoped_transaction(self.installs.engine, context) as connection:
            return connection.execute(select(table).where(
                *scoped(table, context), table.c.mcp_service_id == str(service_id),
            )).mappings().one_or_none()

    def observe_reviewed(
        self, context: TrustedExecutionContext, service_id: UUID, remote: DiscoverySnapshot,
        *, block_call: bool = True,
    ) -> bool:
        row = self.baseline(context, service_id)
        if row is None:
            return False
        self.observe(
            context, row["installation_id"], service_id,
            DiscoverySnapshot.model_validate(row["snapshot"]), remote,
            reviewed=True, block_call=block_call,
        )
        return True

    def observe(self, context: TrustedExecutionContext, installation_id: UUID,
                service_id: UUID, baseline: DiscoverySnapshot, remote: DiscoverySnapshot | None, *,
                reviewed: bool = False, block_call: bool = True,
                failure_code: str | None = None) -> None:
        with scoped_transaction(self.installs.engine, context) as connection:
            self.installs.lock_circuit(connection, context)
            if not block_call:
                table = self.installs.installations
                state = connection.scalar(select(table.c.state).where(
                    *scoped(table, context), table.c.installation_id == installation_id,
                ))
                if state != "Active" or self.installs.receipt(connection, context) is not None:
                    return
            self.installs.require_active(connection, context, installation_id)
            if reviewed:
                anchors = self.baselines
                snapshot = connection.scalar(select(anchors.c.snapshot).where(
                    *scoped(anchors, context), anchors.c.mcp_service_id == str(service_id),
                    anchors.c.installation_id == installation_id,
                ))
                baseline = DiscoverySnapshot.model_validate(snapshot)
            difference = (
                compare_snapshots(baseline, remote) if remote is not None else SnapshotDifference(
                    baseline_digest=baseline.digest,
                    remote_digest=parameter_digest({"error_code": failure_code}),
                    kind=DriftKind.DISCOVERY_UNAVAILABLE,
                    diffs=(Diff(
                        change_type=ChangeType.mod, path="/discovery",
                        detail="远端发现未返回可用快照",
                    ),),
                )
            )
            service_name = connection.scalar(select(mcp_service.c.name).where(
                mcp_service.c.environment_id == str(context.environment_id),
                mcp_service.c.organization_id == str(context.organization_id),
                mcp_service.c.service_id == str(service_id),
                mcp_service.c.status == "Active",
            ))
            if service_name is None:
                raise failure(403, "PLUGIN_MCP_SERVICE_INVALID", "当前范围没有获准 MCP 服务")
            if difference is None:
                return
            drift_id = uuid4()
            connection.execute(self.table.insert().values(
                environment_id=context.environment_id, organization_id=context.organization_id,
                drift_id=drift_id, installation_id=installation_id, mcp_service_id=str(service_id),
                mcp_service_name=service_name, drift_kind=difference.kind.value,
                baseline_digest=difference.baseline_digest, remote_digest=difference.remote_digest,
                diffs_json=[diff.model_dump(mode="json") for diff in difference.diffs],
                status="DriftBlocked", detected_at=datetime.now(UTC),
            ))
            table = self.installs.installations
            connection.execute(table.update().where(*scoped(table, context),
                                                    table.c.installation_id == installation_id)
                               .values(state="DriftBlocked", version=table.c.version + 1,
                                       updated_at=func.now()))
            connection.execute(text("SELECT pg_notify('senly_gov_invalidation', :key)"),
                               {"key": str(drift_id)})
        if block_call:
            raise failure(403, "MCP_DRIFT_BLOCKED", "远端能力未通过已审核基线检查")

    def active_services(self, context: TrustedExecutionContext) -> tuple[UUID, ...]:
        anchors = self.baselines
        installs = self.installs.installations
        with scoped_transaction(self.installs.engine, context) as connection:
            if self.installs.receipt(connection, context) is not None:
                return ()
            service_ids = connection.scalars(select(anchors.c.mcp_service_id).join(
                installs,
                (anchors.c.environment_id == installs.c.environment_id)
                & (anchors.c.organization_id == installs.c.organization_id)
                & (anchors.c.installation_id == installs.c.installation_id),
            ).where(*scoped(anchors, context), installs.c.state == "Active"))
            return tuple(UUID(service) for service in service_ids)

    def approved_destination(
        self, context: TrustedExecutionContext, plugin_id: UUID, endpoint: str,
    ) -> UUID:
        baselines = self.baselines
        installs = self.installs.installations
        table = mcp_service
        with scoped_transaction(self.installs.engine, context) as connection:
            service = connection.execute(select(table.c.service_id, installs.c.installation_id)
                .select_from(baselines.join(installs,
                    (baselines.c.environment_id == installs.c.environment_id)
                    & (baselines.c.organization_id == installs.c.organization_id)
                    & (baselines.c.installation_id == installs.c.installation_id))
                    .join(table, baselines.c.mcp_service_id == table.c.service_id))
                .where(*scoped(baselines, context), installs.c.plugin_id == plugin_id,
                    table.c.environment_id == str(context.environment_id),
                    table.c.organization_id == str(context.organization_id),
                    table.c.endpoint == endpoint, table.c.status == "Active")).one_or_none()
            if service is None:
                raise failure(422, "PLUGIN_MCP_SERVICE_INVALID", "目标插件没有已审核的 MCP 端点")
            self.installs.require_active(connection, context, service.installation_id)
            return UUID(service.service_id)

    def service_links(self, context: TrustedExecutionContext) -> dict[UUID, tuple[UUID, ...]]:
        anchors = self.baselines
        with scoped_transaction(self.installs.engine, context) as connection:
            rows = connection.execute(select(anchors.c.installation_id, anchors.c.mcp_service_id)
                                      .where(*scoped(anchors, context)))
            links: dict[UUID, list[UUID]] = {}
            for installation, service in rows:
                links.setdefault(installation, []).append(UUID(service))
            return {installation: tuple(services) for installation, services in links.items()}

    def record_unavailable(
        self, context: TrustedExecutionContext, service_id: UUID, code: str, *, block_call: bool,
    ) -> None:
        row = self.baseline(context, service_id)
        if row is not None:
            self.observe(
                context, row["installation_id"], service_id,
                DiscoverySnapshot.model_validate(row["snapshot"]), None,
                reviewed=True, block_call=block_call, failure_code=code,
            )

    async def verify_remote(
        self, context: TrustedExecutionContext, service_id: UUID,
        load: Callable[[], Awaitable[DiscoverySnapshot]], *, block_call: bool,
    ) -> None:
        try:
            async with asyncio.timeout(20):
                snapshot = await load()
        except TimeoutError as error:
            self.record_unavailable(
                context, service_id, "MCP_SERVER_TIMEOUT", block_call=block_call,
            )
            if block_call:
                raise ToolingFailure(503, "MCP_SERVER_TIMEOUT", "MCP 发现超时") from error
            return
        except ToolingFailure as error:
            if error.status_code not in (502, 503):
                raise
            self.record_unavailable(context, service_id, error.code, block_call=block_call)
            if block_call:
                raise
            return
        if not self.observe_reviewed(context, service_id, snapshot, block_call=block_call):
            if block_call:
                raise failure(403, "MCP_BASELINE_UNAVAILABLE", "MCP 基线已不可用")

    def _review_snapshot(
        self, connection: Connection, context: TrustedExecutionContext, plugin_id: UUID,
        remote: DiscoverySnapshot, *, initial: bool,
    ) -> None:
        package = self.installs.packages.lookup(connection, context, plugin_id)
        if package["submitted_by"] == context.executor_id:
            raise failure(403, "SELF_APPROVAL_DENIED", "提交人不能签核插件的 MCP 基线")
        if package["status"] != "Published":
            raise failure(409, "PLUGIN_NOT_PUBLISHED", "MCP 基线需要已上架插件")
        manifest = package["manifest_json"]["manifest"]
        if initial and {tool.name for tool in remote.tools} != set(manifest["mcp_tool_refs"]):
            raise failure(422, "PLUGIN_MCP_MANIFEST_MISMATCH", "发现工具与已签核的清单不一致")
        if scan_tool_declarations(plugin_id, list(remote.tools), manifest["outbound_allowlist"]):
            raise failure(422, "PLUGIN_MCP_SCAN_FAILED", "发现能力未通过插件安全扫描")

    def set_initial_baseline(
        self, context: TrustedExecutionContext, installation_id: UUID,
        service_id: UUID, remote: DiscoverySnapshot,
    ) -> None:
        with scoped_transaction(self.installs.engine, context) as connection:
            self.installs.lock_circuit(connection, context)
            installation = self.installs.require_active(connection, context, installation_id)
            self._review_snapshot(connection, context, installation.plugin_id, remote, initial=True)
            connection.execute(self.baselines.insert().values(
                environment_id=context.environment_id, organization_id=context.organization_id,
                mcp_service_id=str(service_id), installation_id=installation_id,
                snapshot=remote.model_dump(mode="json"), reviewed_by=context.executor_id,
            ))

    def review_target(self, context: TrustedExecutionContext, drift_id: UUID) -> UUID:
        with scoped_transaction(self.installs.engine, context) as connection:
            service = connection.scalar(select(self.table.c.mcp_service_id).where(
                *scoped(self.table, context), self.table.c.drift_id == drift_id,
                self.table.c.status == "DriftBlocked",
            ))
            if service is None:
                raise failure(409, "MCP_DRIFT_NOT_PENDING", "当前漂移记录不可签核")
            return UUID(service)

    def revoke(self, context: TrustedExecutionContext, drift_id: UUID,
               version: str, reason: str) -> McpDriftRecord:
        return self.decide(context, drift_id, version, reason)

    def decide(
        self, context: TrustedExecutionContext, drift_id: UUID, version: str, reason: str,
        *, remote: DiscoverySnapshot | None = None,
    ) -> McpDriftRecord:
        with scoped_transaction(self.installs.engine, context) as connection:
            self.installs.lock_circuit(connection, context)
            row = connection.execute(select(self.table).where(
                *scoped(self.table, context), self.table.c.drift_id == drift_id,
            ).with_for_update()).mappings().one_or_none()
            if row is None or row["status"] != "DriftBlocked":
                raise failure(409, "MCP_DRIFT_NOT_PENDING", "当前漂移记录不可吊销")
            table = self.installs.installations
            installation = connection.execute(select(table).where(
                *scoped(table, context), table.c.installation_id == row["installation_id"],
            ).with_for_update()).mappings().one()
            require_version_match(version, installation["version"])
            if installation["state"] != "DriftBlocked":
                raise failure(409, "MCP_DRIFT_NOT_PENDING", "当前安装未处于漂移阻断状态")
            state = "EmergencyDisabled"
            decision_path = "revocation"
            if remote is not None:
                if self.installs.receipt(connection, context) is not None:
                    raise failure(409, "PLUGIN_CIRCUIT_DISABLED", "紧急停用状态禁止恢复")
                expected = (
                    row["baseline_digest"] if row["drift_kind"] == "DISCOVERY_UNAVAILABLE"
                    else row["remote_digest"]
                )
                if remote.digest != expected:
                    raise failure(409, "MCP_DISCOVERY_CHANGED", "最新发现与待审核快照不同")
                self._review_snapshot(
                    connection, context, installation["plugin_id"], remote, initial=False,
                )
                baselines = self.baselines
                changed = connection.execute(baselines.update().where(
                    *scoped(baselines, context),
                    baselines.c.mcp_service_id == row["mcp_service_id"],
                    baselines.c.installation_id == row["installation_id"],
                ).values(snapshot=remote.model_dump(mode="json"), reviewed_by=context.executor_id,
                         reviewed_at=func.now()))
                if changed.rowcount != 1:
                    raise failure(409, "MCP_BASELINE_UNAVAILABLE", "当前安装缺少生效基线")
                state = "Active"
                decision_path = "approval"
            else:
                connection.execute(mcp_service.update().where(
                    mcp_service.c.environment_id == str(context.environment_id),
                    mcp_service.c.organization_id == str(context.organization_id),
                    mcp_service.c.service_id == row["mcp_service_id"],
                ).values(
                    status="Revoked", revision=mcp_service.c.revision + 1, updated_at=func.now(),
                ))
            connection.execute(table.update().where(
                *scoped(table, context), table.c.installation_id == row["installation_id"],
            ).values(state=state, version=table.c.version + 1, updated_at=func.now()))
            updated = connection.execute(self.table.update().where(
                *scoped(self.table, context), self.table.c.drift_id == drift_id,
            ).values(status=state, diffs_json=row["diffs_json"] + [{
                "change_type": "mod", "path": f"/review/{decision_path}", "detail": reason,
            }]).returning(self.table)).mappings().one()
            connection.execute(text("SELECT pg_notify('senly_gov_invalidation', :key)"),
                               {"key": str(drift_id)})
            return self.view(updated)

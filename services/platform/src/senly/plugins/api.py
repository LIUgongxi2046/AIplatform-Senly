from collections.abc import Awaitable, Callable
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field

from senly.contracts.governance_upgrade_models import (
    CredentialBrokerBindingView,
    Decision2,
    EmergencyDisableRequest,
    McpDriftDecisionInput,
    McpDriftRecord,
    PluginInstallation,
    PluginInstallRequest,
    PluginPackage,
    Scope1,
)
from senly.contracts.versions import require_version, require_version_match
from senly.identity.application import bearer
from senly.identity.models import TrustedExecutionContext
from senly.plugins.credentials import CredentialBindings, CredentialInput
from senly.plugins.drift import McpDrifts
from senly.plugins.installations import (
    CircuitReceipt,
    InstallationDirectory,
    OrganizationDisableImpact,
    PluginInstallations,
)
from senly.plugins.packages import PackageActor, PackageRequest, PluginPackages, ScanResult, failure
from senly.tooling.mcp import McpGateway

Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
Version = Annotated[str, Depends(require_version)]
COLLECTION = UUID(int=0)
type Authorize = Callable[[Request, HTTPAuthorizationCredentials | None, UUID, str], PackageActor]
type TestCredential = Callable[[PackageActor, UUID, str, str], Awaitable[None]]


class CanaryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canary_pct: Annotated[int, Field(ge=0, le=100)]


class InstallationVersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plugin_id: UUID


class InstallationBindingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: UUID


class CredentialTestInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    audience: Annotated[str, Field(min_length=1, max_length=512)]
    scope: Annotated[str, Field(pattern=r"^[a-zA-Z0-9:._-]+$", max_length=128)]


class CredentialTestResult(BaseModel):
    state: Literal["Connected"] = "Connected"


class PluginObservation(BaseModel):
    plugin_id: UUID
    installation_id: UUID
    state: str
    calls: int | None
    p95_ms: float | None
    error_rate: float | None
    hook_block_rate: float | None = None
    delegation_failures: int | None = None


def plugin_routes(authorize: Authorize, packages: PluginPackages, installs: PluginInstallations,
                  bindings: CredentialBindings, *, gateway: McpGateway | None = None,
                  test_credential: TestCredential | None = None,
                  resolve_organization_name: Callable[[TrustedExecutionContext], str | None]
                  | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/plugins", tags=["Plugin Governance"])
    drifts = McpDrifts(installs)
    if gateway is not None:
        gateway.review_discovery = drifts.observe_reviewed

    @router.get("/market")
    def market(request: Request, credentials: Credentials) -> list[PluginPackage]:
        return packages.market(authorize(request, credentials, COLLECTION, "plugin.market.read"))

    @router.post("/packages", status_code=201)
    def create(body: PackageRequest, request: Request, credentials: Credentials) -> PluginPackage:
        actor = authorize(request, credentials, body.asset_revision_id, "plugin.package.create")
        return packages.create(actor.context, body)

    @router.get("/packages/{key}/scan")
    def report(key: UUID, request: Request, credentials: Credentials) -> ScanResult:
        actor = authorize(request, credentials, key, "plugin.package.inspect")
        return packages.get_report(actor.context, key)

    @router.post("/packages/{key}/scan")
    def scan(key: UUID, request: Request, credentials: Credentials, version: Version) -> ScanResult:
        actor = authorize(request, credentials, key, "plugin.package.scan")
        return packages.scan(actor.context, key, version)

    @router.post("/packages/{key}/approve")
    def approve(key: UUID, request: Request, credentials: Credentials,
                version: Version) -> PluginPackage:
        actor = authorize(request, credentials, key, "plugin.package.approve")
        return packages.approve(actor.context, key, version)

    @router.get("/installations")
    def installation_directory(request: Request, credentials: Credentials) -> InstallationDirectory:
        actor = authorize(request, credentials, COLLECTION, "plugin.installation.read")
        return installs.list(actor.context)

    @router.post("/installations", status_code=201)
    def install(body: PluginInstallRequest, request: Request,
                credentials: Credentials) -> PluginInstallation:
        actor = authorize(request, credentials, body.plugin_id, "plugin.installation.write")
        return installs.install(actor.context, body, actor.position_ids)

    @router.patch("/installations/{key}/canary")
    def canary(key: UUID, body: CanaryInput, request: Request, credentials: Credentials,
               version: Version) -> PluginInstallation:
        actor = authorize(request, credentials, key, "plugin.installation.write")
        return installs.change_canary(actor.context, key, version, body.canary_pct)

    @router.post("/installations/{key}/upgrade")
    def upgrade(key: UUID, body: InstallationVersionInput, request: Request,
                credentials: Credentials, version: Version) -> PluginInstallation:
        actor = authorize(request, credentials, key, "plugin.installation.write")
        return installs.switch_version(actor.context, key, version, body.plugin_id)

    @router.post("/installations/{key}/bind")
    def bind_installation(key: UUID, body: InstallationBindingInput, request: Request,
                          credentials: Credentials, version: Version) -> PluginInstallation:
        actor = authorize(request, credentials, key, "plugin.installation.write")
        return installs.bind_application(actor.context, key, version, body.application_id)

    @router.post("/installations/{key}/rollback")
    def rollback(key: UUID, request: Request, credentials: Credentials,
                 version: Version) -> PluginInstallation:
        actor = authorize(request, credentials, key, "plugin.installation.write")
        return installs.switch_version(actor.context, key, version, None)

    @router.get("/emergency-disable/impact")
    def emergency_disable_impact(
        request: Request, credentials: Credentials,
    ) -> OrganizationDisableImpact:
        actor = authorize(request, credentials, COLLECTION, "plugin.installation.read")
        name = (
            resolve_organization_name(actor.context)
            if resolve_organization_name is not None
            else None
        )
        return installs.organization_impact(actor.context, organization_name=name)

    @router.post("/emergency-disable")
    def disable(body: EmergencyDisableRequest, request: Request, credentials: Credentials,
                version: Version) -> CircuitReceipt:
        action = ("plugin.disable.global" if body.scope is Scope1.GLOBAL
                  else "plugin.disable.organization")
        actor = authorize(request, credentials, COLLECTION, action)
        return installs.disable(actor.context, body, version)

    @router.get("/credentials")
    def list_credentials(request: Request,
                         credentials: Credentials) -> list[CredentialBrokerBindingView]:
        actor = authorize(request, credentials, COLLECTION, "plugin.credential.read")
        return bindings.list(actor.context)

    @router.get("/observability")
    def observations(request: Request, credentials: Credentials) -> list[PluginObservation]:
        actor = authorize(request, credentials, COLLECTION, "plugin.credential.read")
        links = drifts.service_links(actor.context)
        result = []
        for item in installs.list(actor.context).installations:
            call_count, p95, errors = None, None, None
            if gateway is not None and item.installation_id in links:
                call_count, p95, errors = gateway.call_metrics(
                    actor.context, links[item.installation_id],
                )
            result.append(PluginObservation(
                plugin_id=item.plugin_id, installation_id=item.installation_id,
                state=item.state.value, calls=call_count, p95_ms=p95, error_rate=errors,
            ))
        return result

    @router.put("/credentials")
    def save_credential(body: CredentialInput, request: Request, credentials: Credentials,
                        version: Version) -> CredentialBrokerBindingView:
        actor = authorize(request, credentials, body.plugin_id, "plugin.credential.write")
        return bindings.save(actor.context, body, version)

    @router.post("/credentials/{plugin_id}/test")
    async def test_delegation(
        plugin_id: UUID, body: CredentialTestInput, request: Request, credentials: Credentials,
    ) -> CredentialTestResult:
        actor = authorize(request, credentials, plugin_id, "plugin.credential.test")
        if test_credential is None:
            raise failure(503, "OBO_BROKER_UNAVAILABLE", "当前服务没有配置委托网关")
        await test_credential(actor, plugin_id, body.audience, body.scope)
        return CredentialTestResult()

    @router.get("/mcp-drifts")
    def list_drifts(request: Request, credentials: Credentials,
                    installation_id: UUID | None = None) -> list[McpDriftRecord]:
        actor = authorize(request, credentials, COLLECTION, "plugin.mcp.read")
        return drifts.list(actor.context, installation_id=installation_id)

    @router.post("/installations/{key}/mcp-baselines/{service_id}", status_code=204)
    async def establish_baseline(
        key: UUID, service_id: UUID, request: Request, credentials: Credentials,
    ) -> Response:
        actor = authorize(request, credentials, key, "plugin.mcp.review")
        if gateway is None:
            raise failure(503, "MCP_GATEWAY_UNAVAILABLE", "当前服务没有配置 MCP 网关")
        snapshot = await gateway.discover_snapshot(actor.context, service_id, {})
        drifts.set_initial_baseline(actor.context, key, service_id, snapshot)
        return Response(status_code=204)

    @router.post("/mcp-drifts/{key}/decision")
    async def decide_drift(key: UUID, body: McpDriftDecisionInput, request: Request,
                           credentials: Credentials, version: Version) -> McpDriftRecord:
        actor = authorize(request, credentials, key, "plugin.mcp.review")
        require_version_match(version, body.expected_version)
        if body.decision is Decision2.REVOKE_SERVICE:
            return drifts.revoke(actor.context, key, version, body.reason.strip())
        if gateway is None:
            raise failure(409, "MCP_REVIEW_SNAPSHOT_REQUIRED", "签核需要当前受控发现快照")
        service_id = drifts.review_target(actor.context, key)
        snapshot = await gateway.discover_snapshot(actor.context, service_id, {})
        return drifts.decide(actor.context, key, version, body.reason.strip(), remote=snapshot)

    return router

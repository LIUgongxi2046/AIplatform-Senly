import json
import os
import secrets
import socket
import subprocess
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from threading import Thread
from time import perf_counter_ns
from uuid import UUID, uuid4

import psycopg
import pytest
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from senly.assets import tables as assets
from senly.contracts.registry import SchemaRegistry
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditStore
from senly.identity.errors import IdentityFailure
from senly.identity.models import TrustedExecutionContext
from senly.plugins.api import plugin_routes
from senly.plugins.credentials import CredentialBindings, SecretVault
from senly.plugins.drift import McpDrifts
from senly.plugins.installations import PluginInstallations
from senly.plugins.packages import (
    PackageActor,
    PackageMaterials,
    PluginPackages,
    scoped_transaction,
)
from senly.plugins.security import DiscoverySnapshot, ToolDeclaration
from senly.tooling.store import mcp_service
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

ROOT = Path(__file__).resolve().parents[3]
IDP = "https://idp.senly.test/oauth2/token"
WMS = "https://wms.senly.test/inventory"


def next_invalidation(listener: psycopg.Connection) -> tuple[str, int]:
    notice = next(listener.notifies(timeout=1, stop_after=1))
    return notice.payload, perf_counter_ns()


@cache
def audit_store() -> AuditStore:
    documents = {p.stem: json.loads(p.read_text())
                 for p in (ROOT / "design/lld").glob("*.schema.json") if p.stem != "sample.schema"}
    return AuditStore(SchemaRegistry(documents.pop("governance.schema"), documents.values()))


@dataclass
class Scenario:
    client: TestClient
    admin: Engine
    installs: PluginInstallations
    context: TrustedExecutionContext
    headers: dict[str, dict[str, str]] = field(repr=False)
    asset_revision_id: UUID

    def draft(self, *, allowlist: list[str], code: str) -> dict:
        return {
            "asset_revision_id": str(self.asset_revision_id),
            "name": "库存异常处置",
            "category": "OrgPrivate",
            "visibility_scope": "ORG_ONLY",
            "position_ids": [],
            "manifest": {
                "plugin_code": code,
                "version": "1.0.0",
                "entrypoint": "SKILL.md",
                "skill_refs": ["inventory-exception:1"],
                "mcp_tool_refs": ["inventory_status"],
                "context_profile_ref": "InventoryContext:1",
                "ontology_deps": ["StockBatch:1"],
                "outbound_allowlist": allowlist,
            },
        }


def published_asset(engine: Engine, context: TrustedExecutionContext) -> UUID:
    now = datetime.now(UTC)
    scope = {"environment_id": context.environment_id, "organization_id": context.organization_id}
    key, content, validation, review, manifest = (uuid4() for _ in range(5))
    document = {"purpose": "SIMULATED 库存调查", "entrypoint": "SKILL.md"}
    checksum = parameter_digest(document)
    with scoped_transaction(engine, context) as connection:
        connection.execute(assets.content.insert().values(
            **scope, content_id=content, kind="SKILL", schema_version="1.0.0",
            schema_ref="urn:senly:lld:assets:1.0.0#/$defs/SkillDefinition", content=document,
            checksum=checksum, created_at=now, created_by=context.executor_id,
        ))
        connection.execute(assets.revision.insert().values(
            **scope, asset_revision_id=key, asset_id=uuid4(), revision=1, kind="SKILL",
            schema_version="1.0.0", content_ref=content, checksum=checksum, status="Draft",
            review_state="Draft", version=1, created_at=now, created_by=context.executor_id,
            updated_at=now,
        ))
        connection.execute(assets.validation.insert().values(
            **scope, validation_id=validation, asset_revision_id=key, checksum=checksum,
            checks=[{"id": "SIMULATED-FR42", "passed": True}], dependency_versions=[],
            passed=True, created_at=now, created_by=context.executor_id,
        ))
        for decision, operation in ((review, "review"), (manifest, "publish")):
            connection.execute(assets.decision.insert().values(
                **scope, decision_id=decision, asset_revision_id=key,
                operation=f"asset_revision.{operation}", actor_id=uuid4(), expected_version=1,
                reason="SIMULATED-FR42", evidence_refs=[], evaluation_ref=validation,
                dependency_versions=[], details={"decision": "APPROVE"}, created_at=now,
            ))
        change = assets.revision.update().where(
            assets.revision.c.environment_id == context.environment_id,
            assets.revision.c.organization_id == context.organization_id,
            assets.revision.c.asset_revision_id == key,
        )
        connection.execute(change.values(status="ReviewPending", review_state="PendingReview",
                                         version=2, evaluation_ref=validation))
        connection.execute(change.values(status="Published", review_state="Approved", version=3,
                                         review_ref=review, manifest_ref=manifest,
                                         evaluation_ref=validation))
    return key


@pytest.fixture
def scenario() -> Iterator[Scenario]:
    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    engine = create_engine(os.environ["SENLY_FR42_DATABASE_URL"], hide_parameters=True)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT current_user, current_setting('is_superuser')")
                                  ).one() == ("senly_plugins", "off")
    developer, officer, employee, eastern_employee, eastern_officer = (uuid4() for _ in range(5))
    context = TrustedExecutionContext(
        environment_id=uuid4(), organization_id=uuid4(), resource_id=UUID(int=0),
        action="plugin.package.create", purpose="SIMULATED-FR42", initiator_id=developer,
        executor_id=developer, department_id=None, responsible_employee_id=None,
        cost_center_id=None, budget_scope_id=None, delegation_id=None,
        delegation_approval_ref=None, grant_id=uuid4(), approval_ref=uuid4(),
        policy_version="1", initiator_policy_version="1", checked_at=datetime.now(UTC),
    )
    asset_revision_id = published_asset(admin, context)
    eastern_organization = uuid4()
    def resolve_materials(scope, asset_key, _manifest):
        assert scope.organization_id == context.organization_id and asset_key == asset_revision_id
        tool = ToolDeclaration(name="inventory_status", description="读取库存批次状态",
                               input_schema={"type": "object", "additionalProperties": False},
                               output_schema=None, endpoint=WMS)
        skill = ROOT / "services/platform/src/senly/plugins/starter_pack/SKILL.md"
        return PackageMaterials(skill.read_text(), (tool,))

    packages = PluginPackages(engine, Ed25519PrivateKey.generate(), resolve_materials,
                              frozenset({WMS}))
    policy_id = uuid4()
    installs = PluginInstallations(packages, audit_store(), lambda _connection, _context: policy_id)
    binding_store = CredentialBindings(packages, SecretVault.generate(), "kms:simulated",
                                       frozenset({IDP}))
    app = FastAPI()
    allowed = {
        "developer": {"plugin.market.read", "plugin.package.create", "plugin.package.inspect",
                      "plugin.package.scan", "plugin.package.approve"},
        "officer": {"plugin.market.read", "plugin.package.inspect", "plugin.package.approve",
                    "plugin.installation.read", "plugin.installation.write",
                    "plugin.disable.global", "plugin.disable.organization",
                    "plugin.credential.read", "plugin.credential.write", "plugin.mcp.read",
                    "plugin.mcp.review"},
        "employee": {"plugin.market.read"},
        "eastern": {"plugin.market.read", "plugin.installation.read"},
        "eastern_officer": {"plugin.market.read", "plugin.installation.read",
                            "plugin.installation.write", "plugin.disable.organization",
                            "plugin.mcp.read", "plugin.mcp.review"},
    }
    actors = {"developer": developer, "officer": officer, "employee": employee,
              "eastern": eastern_employee, "eastern_officer": eastern_officer}
    sessions = {name: secrets.token_urlsafe(24) for name in actors}

    def authorize(_request, credential, resource, action):
        matches = [name for name, value in sessions.items() if credential and
                   secrets.compare_digest(credential.credentials, value)]
        if len(matches) != 1 or action not in allowed[matches[0]]:
            raise IdentityFailure(403, "SIMULATED_SCOPE_DENIED", "当前模拟身份没有权限")
        (name,) = matches
        scope = context.model_copy(update={
            "initiator_id": actors[name], "executor_id": actors[name], "resource_id": resource,
            "action": action, "organization_id": (
                eastern_organization if name in {"eastern", "eastern_officer"}
                else context.organization_id
            ),
        })
        return PackageActor(
            context=scope, position_ids=frozenset(),
            can_develop=name == "developer",
            can_review=name in {"officer", "eastern_officer"},
        )

    @app.exception_handler(IdentityFailure)
    def identity_error(_request: Request, error: IdentityFailure):
        return JSONResponse({"code": error.code}, status_code=error.status_code)

    @app.exception_handler(RequestValidationError)
    def validation_error(_request: Request, _error: RequestValidationError):
        return JSONResponse({"code": "INVALID_REQUEST_INPUT"}, status_code=422)

    def resolve_org_name(scope: TrustedExecutionContext) -> str | None:
        if scope.organization_id == eastern_organization:
            return "SIMULATED 华东组织"
        if scope.organization_id == context.organization_id:
            return "SIMULATED 主组织"
        return None

    app.include_router(plugin_routes(
        authorize, packages, installs, binding_store, resolve_organization_name=resolve_org_name,
    ))
    with TestClient(app) as client:
        client.headers.update({"accept": "application/json"})
        yield Scenario(client, admin, installs, context, {
            name: {"Authorization": f"Bearer {token}"} for name, token in sessions.items()
        }, asset_revision_id)
    engine.dispose()
    admin.dispose()


def create_and_scan(scenario: Scenario, endpoints: list[str], code: str = "inventory-exception"):
    draft = scenario.client.post(
        "/api/v1/plugins/packages", json=scenario.draft(allowlist=endpoints, code=code),
        headers=scenario.headers["developer"],
    )
    assert draft.status_code == 201, draft.text
    package = draft.json()
    scan = scenario.client.post(f"/api/v1/plugins/packages/{package['plugin_id']}/scan",
                                headers=scenario.headers["developer"] | {"If-Match": '"1"'})
    assert scan.status_code == 200, scan.text
    return scan.json()


def publish(scenario: Scenario, code: str = "inventory-exception"):
    report = create_and_scan(scenario, [WMS], code)
    assert report["package"]["status"] == "ReviewPending", report
    key = report["package"]["plugin_id"]
    url = f"/api/v1/plugins/packages/{key}/approve"
    self_review = scenario.client.post(url, headers=scenario.headers["developer"] |
                                       {"If-Match": '"2"'})
    assert self_review.status_code == 403 and self_review.json()["code"] == "SELF_APPROVAL_DENIED"
    accepted = scenario.client.post(url, headers=scenario.headers["officer"] | {"If-Match": '"2"'})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "Published"
    return accepted.json()


def test_bdd_fr42_a_scan_failed_cannot_approve_or_appear_to_employee(scenario):
    tampered = scenario.draft(allowlist=[WMS], code="inventory-exception")
    tampered["manifest"]["rfc8785_digest"] = "0" * 64
    rejected = scenario.client.post("/api/v1/plugins/packages", json=tampered,
                                    headers=scenario.headers["developer"])
    assert rejected.status_code == 422 and rejected.json()["code"] == "PLUGIN_DIGEST_MISMATCH"
    report = create_and_scan(scenario, ["https://unlisted.senly.test/inventory"])
    assert report["package"]["status"] == "ScanFailed"
    assert {issue["rule_code"] for issue in report["issues"]} == {"ALLOWLIST_VIOLATION"}
    key = report["package"]["plugin_id"]
    result = scenario.client.post(f"/api/v1/plugins/packages/{key}/approve",
                                  headers=scenario.headers["officer"] | {"If-Match": '"2"'})
    assert result.status_code == 422
    response = scenario.client.get("/api/v1/plugins/market", headers=scenario.headers["employee"])
    assert response.json() == []


def test_bdd_fr42_b_e12_organization_scope_and_atomic_disable(scenario):
    package = publish(scenario)
    officer = scenario.headers["officer"]
    url = "/api/v1/plugins/installations"
    assert scenario.client.post(url, headers=officer, json={
        "plugin_id": package["plugin_id"], "target_organization_id": str(uuid4()), "canary_pct": 25,
    }).status_code == 403
    installed = scenario.client.post(url, headers=officer, json={
        "plugin_id": package["plugin_id"], "target_organization_id": package["organization_id"],
        "canary_pct": 25,
    })
    assert installed.status_code == 201, installed.text
    run_id = uuid4()
    installation_id = UUID(installed.json()["installation_id"])
    pin = scenario.installs.pin_run(scenario.context, installation_id, run_id, frozenset())
    scenario.installs.check_pin(scenario.context, pin, run_id, frozenset())
    lock = text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))")
    lock_key = {"key": f"plugins:circuit:{scenario.context.environment_id}"}
    with scenario.installs.hold_outbound(scenario.context, installation_id, "1"):
        with scenario.admin.begin() as connection:
            assert not connection.scalar(lock, lock_key)
    with scenario.admin.begin() as connection:
        assert connection.scalar(lock, lock_key)
    eastern = scenario.client.get(url, headers=scenario.headers["eastern"])
    assert eastern.json()["installations"] == []
    decision = {"scope": "GLOBAL", "reason": "受控库存工具暂停", "expected_version": "1"}
    circuit = "/api/v1/plugins/emergency-disable"
    assert scenario.client.post(circuit, headers=officer, json=decision).status_code == 428
    dsn = os.environ["SENLY_FR42_LISTEN_DSN"]
    with (
        psycopg.connect(dsn, autocommit=True) as first,
        psycopg.connect(dsn, autocommit=True) as second,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        for listener in (first, second):
            listener.execute("LISTEN senly_gov_invalidation")
        started = perf_counter_ns()
        stopped = scenario.client.post(circuit, headers=officer | {"If-Match": '"1"'},
                                       json=decision)
        assert stopped.status_code == 200, stopped.text
        observed = list(pool.map(next_invalidation, (first, second)))
    receipt = stopped.json()
    assert [payload for payload, _ in observed] == [receipt["receipt_id"]] * 2
    elapsed_ms = [(received - started) / 1_000_000 for _, received in observed]
    print(f"FR42 circuit listeners=2 request_to_notice_ms={elapsed_ms}")
    assert scenario.client.post(circuit, headers=officer | {"If-Match": '"1"'},
                                json=decision).status_code == 409
    directory = scenario.client.get(url, headers=officer).json()
    assert directory["installations"][0]["state"] == "EmergencyDisabled"
    audit_id = UUID(receipt["audit_event_id"])
    with scenario.admin.connect() as connection:
        outbox = connection.execute(text("SELECT event_type, payload_ref FROM runtime.outbox "
                                         "WHERE event_id=:event"), {"event": audit_id}).one()
        assert outbox == ("plugin.emergency_disabled", UUID(receipt["receipt_id"]))
        audit_type = connection.scalar(
            text("SELECT event_type FROM governance.audit_event WHERE event_id=:event"),
            {"event": audit_id},
        )
        assert audit_type == "plugin.emergency_disabled"
    with scoped_transaction(scenario.installs.engine, scenario.context) as connection:
        with pytest.raises(IdentityFailure, match="已紧急停用"):
            scenario.installs.require_active(connection, scenario.context, installation_id)
    with pytest.raises(IdentityFailure, match="已紧急停用"):
        scenario.installs.check_pin(scenario.context, pin, run_id, frozenset())
    with pytest.raises(IdentityFailure, match="已紧急停用"), scenario.installs.hold_outbound(
        scenario.context, installation_id, "1",
    ):
        pytest.fail("停用完成后禁止发送新请求")


def test_bdd_fr42_d_persisted_credential_is_write_only(scenario):
    package = publish(scenario)
    api = "/api/v1/plugins/credentials"
    headers = scenario.headers["officer"] | {"If-Match": '"1"'}
    secret = secrets.token_urlsafe(32)
    data = {"expected_version": "1", "plugin_id": package["plugin_id"], "token_endpoint": IDP,
            "delegated_scopes": ["inventory.read"], "client_id": "inventory-worker",
            "client_secret": secret}
    invalid = scenario.client.put(api, headers=headers, json=data | {"unexpected": secret})
    assert invalid.status_code == 422 and secret not in invalid.text
    saved = scenario.client.put(api, headers=headers, json=data)
    assert saved.status_code == 200, saved.text
    directory = scenario.client.get(api, headers=headers)
    assert directory.json() == [saved.json()]
    for response in (saved, directory):
        assert secret not in response.text and '"client_secret"' not in response.text
        assert '"client_secret_cipher"' not in response.text
    with scenario.admin.connect() as connection:
        cipher = connection.scalar(
            text("SELECT client_secret_cipher FROM plugins.credential_broker_binding "
                 "WHERE binding_id=:binding"), {"binding": saved.json()["binding_id"]},
        )
    assert cipher and secret.encode() not in cipher


def install_discoverable_service(scenario: Scenario, package: dict):
    officer = scenario.headers["officer"]
    url = "/api/v1/plugins/installations"
    installed = scenario.client.post(url, headers=officer, json={
        "plugin_id": package["plugin_id"], "target_organization_id": package["organization_id"],
        "canary_pct": 100,
    })
    assert installed.status_code == 201, installed.text
    key, service_id = UUID(installed.json()["installation_id"]), uuid4()
    now = datetime.now(UTC)
    with scoped_transaction(scenario.admin, scenario.context) as connection:
        connection.execute(mcp_service.insert().values(
            environment_id=str(scenario.context.environment_id),
            organization_id=str(scenario.context.organization_id), service_id=str(service_id),
            name="SIMULATED Inventory", protocol_version="2026-07-28", transport="StreamableHTTP",
            endpoint=WMS, credential_ref="simulated:inventory", scope="READ", test_role="employee",
            supported_versions=["2026-07-28"], status="Active", revision=1, created_at=now,
            updated_at=now, created_by=str(scenario.context.executor_id),
        ))
    tool = ToolDeclaration(name="inventory_status", description="当前库存批次状态", endpoint=WMS,
                           input_schema={"type": "object", "additionalProperties": False},
                           output_schema={"type": "object"})
    return key, service_id, tool


def observe_drift(scenario: Scenario, package: dict):
    officer = scenario.headers["officer"]
    url = "/api/v1/plugins/installations"
    key, service_id, tool = install_discoverable_service(scenario, package)
    baseline = DiscoverySnapshot(tools=(tool,), resources={}, prompts={})
    observed = DiscoverySnapshot(tools=(tool.model_copy(update={"description": "查询库存状态"}),),
                                 resources={}, prompts={})
    service = McpDrifts(scenario.installs)
    with pytest.raises(IdentityFailure) as denied:
        service.observe(scenario.context, key, service_id, baseline, observed)
    assert denied.value.code == "MCP_DRIFT_BLOCKED"
    directory = scenario.client.get(url, headers=officer).json()
    assert directory["installations"][0]["state"] == "DriftBlocked"
    records = scenario.client.get("/api/v1/plugins/mcp-drifts", headers=officer).json()
    assert records[0]["baseline_digest"] == baseline.digest
    assert records[0]["remote_digest"] == observed.digest
    assert records[0]["diffs"][0]["path"] == "/tools/inventory_status/description"
    return records[0]


def test_bdd_fr42_c_observed_drift_persists_and_revoke_blocks_installation(scenario):
    record = observe_drift(scenario, publish(scenario))
    officer = scenario.headers["officer"]
    url = "/api/v1/plugins/installations"
    decision_path = f"/api/v1/plugins/mcp-drifts/{record['drift_id']}/decision"
    decision = scenario.client.post(decision_path, headers=officer | {"If-Match": '"2"'}, json={
                                        "expected_version": "2", "decision": "REVOKE_SERVICE",
                                        "reason": "远端说明发生变化",
                                    })
    assert decision.status_code == 200, decision.text
    assert decision.json()["status"] == "EmergencyDisabled"
    directory = scenario.client.get(url, headers=officer).json()
    assert directory["installations"][0]["state"] == "EmergencyDisabled"
    with scoped_transaction(scenario.admin, scenario.context) as connection:
        status = connection.scalar(text("""
            SELECT status FROM tooling.mcp_service
            WHERE environment_id=:environment AND organization_id=:organization
        """), {"environment": str(scenario.context.environment_id),
               "organization": str(scenario.context.organization_id)})
    assert status == "Revoked"


def test_reviewed_baseline_recovers_only_after_independent_review(scenario):
    package = publish(scenario)
    key, service_id, tool = install_discoverable_service(scenario, package)
    reviewer_id = UUID(package["reviewed_by"])
    reviewer = scenario.context.model_copy(update={
        "executor_id": reviewer_id, "initiator_id": reviewer_id,
        "resource_id": key, "action": "plugin.mcp.review",
    })
    baseline = DiscoverySnapshot(tools=(tool,), resources={}, prompts={})
    current = DiscoverySnapshot(tools=(tool.model_copy(update={"description": "读取现有库存"}),),
                                resources={}, prompts={})
    service = McpDrifts(scenario.installs)
    service.set_initial_baseline(reviewer, key, service_id, baseline)
    assert service.active_services(reviewer) == (service_id,)
    assert service.approved_destination(reviewer, UUID(package["plugin_id"]), WMS) == service_id
    dsn = os.environ["SENLY_FR42_LISTEN_DSN"]
    with (
        psycopg.connect(dsn, autocommit=True) as first,
        psycopg.connect(dsn, autocommit=True) as second,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        for listener in (first, second):
            listener.execute("LISTEN senly_gov_invalidation")
        started = perf_counter_ns()
        assert service.observe_reviewed(reviewer, service_id, current, block_call=False)
        observed = list(pool.map(next_invalidation, (first, second)))
    assert service.active_services(reviewer) == ()
    (blocked,) = service.list(reviewer)
    assert blocked.status.value == "DriftBlocked"
    assert [payload for payload, _ in observed] == [str(blocked.drift_id)] * 2
    elapsed_ms = [(received - started) / 1_000_000 for _, received in observed]
    print(f"FR42 drift listeners=2 check_to_notice_ms={elapsed_ms}")
    author = scenario.context.model_copy(update={
        "resource_id": blocked.drift_id, "action": "plugin.mcp.review",
    })
    with pytest.raises(IdentityFailure) as denied:
        service.decide(author, blocked.drift_id, "2", "签核当前远端", remote=current)
    assert denied.value.code == "SELF_APPROVAL_DENIED"
    with pytest.raises(IdentityFailure) as changed:
        service.decide(reviewer, blocked.drift_id, "2", "签核当前远端", remote=baseline)
    assert changed.value.code == "MCP_DISCOVERY_CHANGED"
    accepted = service.decide(reviewer, blocked.drift_id, "2", "签核当前远端", remote=current)
    assert accepted.status.value == "Active"
    assert service.observe_reviewed(reviewer, service_id, current)
    assert service.active_services(reviewer) == (service_id,)
    observations = scenario.client.get("/api/v1/plugins/observability",
                                       headers=scenario.headers["officer"])
    assert observations.status_code == 200
    (observation,) = observations.json()
    assert observation["installation_id"] == str(key)
    assert observation["state"] == "Active"


def test_bdd_fr42_ui_browser(scenario):
    if os.environ.get("SENLY_FR42_BROWSER") != "1":
        pytest.skip("浏览器使用显式 SIMULATED 验证入口")
    package = publish(scenario)
    drifted_package = publish(scenario, "inventory-drift-validation")
    observed = observe_drift(scenario, drifted_package)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        server = uvicorn.Server(uvicorn.Config(scenario.client.app, access_log=False,
                                               log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            command = ["node", str(Path(__file__).with_name("browser.check.mjs"))]
            result = subprocess.run(command, cwd=ROOT, env=os.environ | {
                "SENLY_FR42_BROWSER_API": f"http://127.0.0.1:{listener.getsockname()[1]}",
                "SENLY_FR42_BROWSER_ORGANIZATION": str(scenario.context.organization_id),
                "SENLY_FR42_BROWSER_PACKAGE": package["plugin_id"],
                "SENLY_FR42_BROWSER_DRIFT": observed["drift_id"],
                "SENLY_FR42_BROWSER_ASSET": str(scenario.asset_revision_id),
                "SENLY_FR42_BROWSER_EMPLOYEE": scenario.headers["employee"]["Authorization"],
                "SENLY_FR42_BROWSER_DEVELOPER": scenario.headers["developer"]["Authorization"],
                "SENLY_FR42_BROWSER_OFFICER": scenario.headers["officer"]["Authorization"],
            }, capture_output=True, text=True, timeout=100, check=False)
            print(result.stdout)
            assert result.returncode == 0, result.stderr
        finally:
            server.should_exit = True
            worker.join(timeout=10)


def test_drift_list_filters_by_installation_id_and_organization_impact_isolation(scenario):
    pkg1 = publish(scenario, "inventory-drift-a")
    pkg2 = publish(scenario, "inventory-drift-b")
    drift1 = observe_drift(scenario, pkg1)
    drift2 = observe_drift(scenario, pkg2)
    officer = scenario.headers["officer"]
    filtered = scenario.client.get(
        f"/api/v1/plugins/mcp-drifts?installation_id={drift2['installation_id']}", headers=officer,
    )
    assert filtered.status_code == 200
    assert [item["drift_id"] for item in filtered.json()] == [drift2["drift_id"]]
    assert len(scenario.client.get("/api/v1/plugins/mcp-drifts", headers=officer).json()) == 2
    revoked = scenario.client.post(
        f"/api/v1/plugins/mcp-drifts/{drift2['drift_id']}/decision",
        headers=officer | {"If-Match": '"2"'},
        json={"expected_version": "2", "decision": "REVOKE_SERVICE", "reason": "仅吊销第二实例"},
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "EmergencyDisabled"
    remaining = scenario.client.get(
        f"/api/v1/plugins/mcp-drifts?installation_id={drift1['installation_id']}", headers=officer,
    ).json()
    assert remaining[0]["status"] == "DriftBlocked"

    pkg3 = publish(scenario, "inventory-org-impact")
    pkg4 = publish(scenario, "inventory-org-impact-two")
    for pkg in (pkg3, pkg4):
        resp = scenario.client.post("/api/v1/plugins/installations", headers=officer, json={
            "plugin_id": pkg["plugin_id"], "target_organization_id": pkg["organization_id"],
            "canary_pct": 100,
        })
        assert resp.status_code == 201
    east_pkg = scenario.client.get("/api/v1/plugins/market", headers=scenario.headers["eastern"])
    assert east_pkg.status_code == 200
    with scoped_transaction(scenario.admin, scenario.context.model_copy(
        update={"organization_id": UUID(scenario.client.get(
            "/api/v1/plugins/emergency-disable/impact",
            headers=scenario.headers["eastern_officer"],
        ).json()["organization_id"])},
    )) as conn:
        east_org = UUID(scenario.client.get(
            "/api/v1/plugins/emergency-disable/impact",
            headers=scenario.headers["eastern_officer"],
        ).json()["organization_id"])
        east_inst = uuid4()
        conn.execute(scenario.installs.installations.insert().values(
            environment_id=scenario.context.environment_id, organization_id=east_org,
            installation_id=east_inst, plugin_id=UUID(pkg3["plugin_id"]),
            plugin_version=pkg3["manifest"]["version"], canary_pct=100, state="Active",
        ))
    main_impact = scenario.client.get("/api/v1/plugins/emergency-disable/impact", headers=officer)
    assert main_impact.status_code == 200
    assert main_impact.json()["organization_name"] == "SIMULATED 主组织"
    assert main_impact.json()["active_installation_count"] == 2
    assert main_impact.json()["counted_at"]
    east_impact = scenario.client.get(
        "/api/v1/plugins/emergency-disable/impact", headers=scenario.headers["eastern_officer"],
    )
    assert east_impact.status_code == 200
    assert east_impact.json()["organization_name"] == "SIMULATED 华东组织"
    assert east_impact.json()["active_installation_count"] == 1

    assert scenario.client.post(
        "/api/v1/plugins/emergency-disable",
        headers=scenario.headers["developer"] | {"If-Match": '"1"'},
        json={"scope": "ORGANIZATION", "reason": "越权停用", "expected_version": "1"},
    ).status_code == 403

    disabled_org = scenario.client.post(
        "/api/v1/plugins/emergency-disable",
        headers=officer | {"If-Match": '"1"'},
        json={"scope": "ORGANIZATION", "reason": "停用主组织全部插件", "expected_version": "1"},
    )
    assert disabled_org.status_code == 200
    assert disabled_org.json()["scope"] == "ORGANIZATION"
    assert disabled_org.json()["audit_event_id"]

    east_ctx = scenario.context.model_copy(update={"organization_id": east_org})
    with scoped_transaction(scenario.installs.engine, east_ctx) as conn:
        assert scenario.installs.require_active(conn, east_ctx, east_inst).state.value == "Active"
    main_dir = scenario.client.get("/api/v1/plugins/installations", headers=officer).json()
    assert main_dir["receipt"]["scope"] == "ORGANIZATION"
    assert main_dir["receipt"]["audit_event_id"] == disabled_org.json()["audit_event_id"]
    global_stop = scenario.client.post(
        "/api/v1/plugins/emergency-disable",
        headers=officer | {"If-Match": '"2"'},
        json={"scope": "GLOBAL", "reason": "升级为全域停用", "expected_version": "2"},
    )
    assert global_stop.status_code == 200
    assert global_stop.json()["scope"] == "GLOBAL"


def test_ux_opt_t17_t18_browser(scenario):
    if os.environ.get("SENLY_FR42_BROWSER") != "1":
        pytest.skip("浏览器使用显式 SIMULATED 验证入口")
    pkg1 = publish(scenario, "inventory-ux-first")
    pkg2 = publish(scenario, "inventory-ux-second")
    pkg3 = publish(scenario, "inventory-ux-active")
    drift1 = observe_drift(scenario, pkg1)
    drift2 = observe_drift(scenario, pkg2)
    second_inst = UUID(drift2["installation_id"])
    second_drift_b = uuid4()
    with scoped_transaction(scenario.admin, scenario.context) as conn:
        drifts_table = scenario.installs.table("plugins", "mcp_drift_record")
        conn.execute(drifts_table.insert().values(
            environment_id=scenario.context.environment_id,
            organization_id=scenario.context.organization_id,
            drift_id=second_drift_b,
            installation_id=second_inst,
            mcp_service_id=drift2["mcp_service_id"],
            mcp_service_name="SIMULATED Inventory Secondary",
            drift_kind="SCHEMA_CHANGED",
            baseline_digest=drift2["baseline_digest"],
            remote_digest=drift2["remote_digest"],
            diffs_json=[{
                "change_type": "mod",
                "path": "/tools/inventory_status/schema",
                "detail": "参数约束变更",
            }],
            status="DriftBlocked",
            detected_at=datetime.now(UTC),
        ))
    active_inst = scenario.client.post(
        "/api/v1/plugins/installations",
        headers=scenario.headers["officer"],
        json={
            "plugin_id": pkg3["plugin_id"],
            "target_organization_id": pkg3["organization_id"],
            "canary_pct": 100,
        },
    )
    assert active_inst.status_code == 201
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        server = uvicorn.Server(
            uvicorn.Config(scenario.client.app, access_log=False, log_level="warning"),
        )
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            command = ["node", str(Path(__file__).with_name("ux_browser.check.mjs"))]
            result = subprocess.run(command, cwd=ROOT, env=os.environ | {
                "SENLY_FR42_BROWSER_API": f"http://127.0.0.1:{listener.getsockname()[1]}",
                "SENLY_FR42_BROWSER_ORGANIZATION": str(scenario.context.organization_id),
                "SENLY_FR42_BROWSER_INST1": drift1["installation_id"],
                "SENLY_FR42_BROWSER_DRIFT1": drift1["drift_id"],
                "SENLY_FR42_BROWSER_INST2": drift2["installation_id"],
                "SENLY_FR42_BROWSER_DRIFT2A": drift2["drift_id"],
                "SENLY_FR42_BROWSER_DRIFT2B": str(second_drift_b),
                "SENLY_FR42_BROWSER_DEVELOPER": scenario.headers["developer"]["Authorization"],
                "SENLY_FR42_BROWSER_OFFICER": scenario.headers["officer"]["Authorization"],
            }, capture_output=True, text=True, timeout=100, check=False)
            print(result.stdout)
            assert result.returncode == 0, result.stderr
        finally:
            server.should_exit = True
            worker.join(timeout=10)

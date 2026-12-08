import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from senly.assets.revisions import AssetService
from senly.catalog.drafts import CatalogFailure
from senly.catalog.releases import ApplicationReleases
from senly.contracts.catalog_wire_models import CatalogPublishInput
from senly.contracts.core_models import Kind1, WaitDecision1, WaitDecisionInput
from senly.contracts.governance_upgrade_models import StageOntologyActionInput
from senly.contracts.models import Authority, BusinessState, CreateRunRequest, RunInput3
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.ontology.dispatch import OntologyDispatch
from senly.ontology.proposals import proposal_view, stage_proposal
from senly.ontology.service import OntologyFailure
from senly.quality.evaluation import EvaluationService
from senly.runtime.admission import (
    ActionPublication,
    Admission,
    NodeDefinition,
    SimulatedManifestProvider,
)
from senly.runtime.results import ResultStore, RunScope, set_scope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from senly.tooling import store as tool_store
from senly.tooling.service import Tooling
from senly.tooling.transport import ApplicationTransport
from sqlalchemy import create_engine, text
from test_governance import ROOT as API_PATH
from test_governance import edge, seed_registered_source

from tests.acceptance.group9_support import DEVELOPER, ROOT, schemas

SCHEMA = "urn:senly:simulated:inventory-write:1.0.0"
INPUT = f"{SCHEMA}#/$defs/StockBatch"


class InventoryManifest(SimulatedManifestProvider):
    def verify_completion_in_transaction(self, connection, scope, completion_rule_ref):
        return connection.scalar(text("""
            SELECT EXISTS (SELECT 1 FROM ontology.action_proposal p
              JOIN integration.action_receipt receipt USING (environment_id, organization_id)
              WHERE p.environment_id=:environment_id AND p.organization_id=:organization_id
                AND p.run_id=:run_id AND receipt.action_id=p.cp03_action_id AND p.state='Verified')
        """), scope.parameters()) is True


def runtime_schemas():
    documents = [json.loads(path.read_text())
                 for path in (ROOT / "design/lld").glob("*.schema.json")
                 if path.name not in {"sample.schema.json", "shared.schema.json"}]
    documents.append({
        "$id": SCHEMA, "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": {
            "Parameters": {"type": "object", "required": ["reason"], "additionalProperties": False,
                           "properties": {"reason": {"type": "string", "minLength": 1}}},
            "StockBatch": {"type": "object", "required": ["batch_id"],
                           "properties": {"batch_id": {"type": "string", "format": "uuid"}}},
            "Receipt": {"type": "object",
                        "required": ["source_receipt_ref", "source_state", "source_version"],
                        "properties": {name: {"type": "string", "minLength": 1} for name in (
                            "source_receipt_ref", "source_state", "source_version",
                        )}},
        },
    })
    return SchemaRegistry(
        json.loads((ROOT / "design/lld/shared.schema.json").read_text()), documents,
    )


def actor(ontology, action: str, resource: UUID, principal: UUID):
    return TrustedExecutionContext(
        environment_id=ontology.environment_id, organization_id=ontology.organization_id,
        resource_id=resource, action=action, purpose="SIMULATED-FR41", initiator_id=principal,
        executor_id=principal, department_id=None,
        responsible_employee_id=None, cost_center_id=None,
        budget_scope_id=None, delegation_id=None, delegation_approval_ref=None, grant_id=uuid4(),
        approval_ref=uuid4(), policy_version="1", initiator_policy_version="1",
        checked_at=datetime.now(UTC),
    )


def configuration(ontology, engine, source: UUID, approver: UUID):
    now = datetime.now(UTC)
    scope = {
        "environment_id": str(ontology.environment_id),
        "organization_id": str(ontology.organization_id),
    }
    tool_id, policy, rule_id = uuid4(), uuid4(), uuid4()
    definition = {
        "kind": "ACTION", "name": "库存冻结", "description": "SIMULATED 库存冻结规则",
        "allowed_subject_policy_ref": str(uuid4()), "precondition_ref": str(uuid4()),
        "approval_policy_ref": str(policy), "idempotency_policy_ref": str(uuid4()),
        "current_state_schema_ref": f"{SCHEMA}#/$defs/StockBatch",
        "parameter_schema_ref": f"{SCHEMA}#/$defs/Parameters",
        "business_key_schema_ref": f"{SCHEMA}#/$defs/Parameters",
        "tool_binding": {"resource_id": str(tool_id), "revision": "1"}, "source_id": str(source),
        "completion_evidence_schema_ref": f"{SCHEMA}#/$defs/Receipt", "scope_ref": str(uuid4()),
        "owner_id": str(DEVELOPER),
    }
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO identity.principal(environment_id, principal_id, issuer, subject, kind,
                display_name, status, enabled, authentication_version, tokens_valid_after,
                allowed_client_ids, policy_version, delegations)
            VALUES (:environment_id, :approver, 'urn:senly:simulated', :subject, 'EMPLOYEE',
                'SIMULATED Approver', 'Active', true, 1, now(), ARRAY['simulated-web'], 1, '[]')
        """), scope | {"approver": approver, "subject": str(approver)})
        connection.execute(text("""
            INSERT INTO identity.resource_grant(
                environment_id, grant_id, principal_id, organization_id,
                resource_id, approval_ref, action, purpose, valid_from, valid_until)
            VALUES (:environment_id, :grant, :approver, :organization_id, :policy, :approval,
                'action.approve', 'SIMULATED-FR41',
                now()-interval '1 minute', now()+interval '1 hour')
        """), scope | {
            "grant": uuid4(), "approver": approver, "policy": policy, "approval": uuid4(),
        })
        connection.execute(tool_store.api_registry.insert().values(
            **scope, api_id="WMS-SIMULATED", revision=1,
            created_at=now, created_by=str(DEVELOPER), updated_at=now,
            name="SIMULATED Inventory", category="Inventory", direction="Enterprise",
            project_name="FR41",
            system_name="WMS", method="POST", path="/inventory/hold", operation_id="holdInventory",
            api_version="v1", stage="Published", owner_name="SIMULATED", scope="Inventory",
            description="SIMULATED Inventory Hold", api_environment="SIMULATED",
        ))
        connection.execute(tool_store.tool.insert().values(
            **scope, resource_id=tool_id, tool_id="holdInventory", revision=1, created_at=now,
            created_by=str(DEVELOPER), updated_at=now, name="Inventory Hold", category="Inventory",
            system_name="WMS", protocol="REST", operation="holdInventory",
            mode="Write", tool_version="1", status="Enabled", scope="Inventory",
            resource_scope="Inventory", credential_ref="SIMULATED-WMS",
            owner_name="SIMULATED", api_id="WMS-SIMULATED", input_schema={"type": "object"},
            output_schema={"type": "object"}, policy={"approval_required": True},
            verification_state="Passed",
        ))
        connection.execute(tool_store.tool_version.insert().values(
            **scope, tool_id="holdInventory", tool_version="1",
            registered_at=now, actor="SIMULATED",
            change_note="SIMULATED CP03", status="Enabled",
        ))
        connection.execute(text("""
            INSERT INTO ontology.rule_definition(
                environment_id, organization_id, rule_id, name, kind,
                inputs_text, outputs_text, unit, subject, approval, tool,
                unique_key, completion_state,
                description, status, owner_id, owner_name, definition, validation_state, created_at,
                updated_at, created_by) VALUES (
                :environment_id, :organization_id, :rule, 'Inventory hold',
                'ACTION', 'reason', 'receipt', '-', 'batch', 'approval', 'tool', 'key',
                'Verified', 'SIMULATED', 'Published', :owner, 'SIMULATED',
                CAST(:definition AS jsonb), 'PASSED', now(), now(), :owner)
        """), scope | {
            "rule": str(rule_id), "owner": str(DEVELOPER), "definition": json.dumps(definition),
        })
    return rule_id, tool_id


def test_bdd_fr41_c_application_release_reads_lineage_gate(ontology):
    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    engine = create_engine(admin.url.set(username="senly_c03_runtime"), hide_parameters=True)
    plugin, application = uuid4(), uuid4()
    relationship = edge(ontology, "PLUGIN", str(plugin), "APPLICATION", str(application))
    assert ontology.client.post(f"{API_PATH}/lineage", json=relationship).status_code == 201
    affected = ontology.client.post(f"{API_PATH}/lineage/impact", json={
        "kind": "PLUGIN", "resource_id": str(plugin), "revision": "v2",
    })
    assert affected.status_code == 200, affected.text
    registry = runtime_schemas()
    runs = RunService(StreamStore(engine, ResultStore(registry, {}), timedelta(hours=1)),
                      SimulatedManifestProvider({}), mode="SIMULATED")
    assets = AssetService(engine, registry, lambda _connection, context, resource, action:
        context.model_copy(update={"resource_id": resource, "action": action}))
    publisher = ApplicationReleases(EvaluationService(runs, assets, timedelta(hours=1)))
    body = CatalogPublishInput.model_validate({
        "application_id": str(application), "revision": "2", "evaluation_id": str(uuid4()),
        "dependency_versions": [{"resource_id": str(plugin), "version": "2"}],
        "review_ref": str(uuid4()), "reason": "发布库存异常处理应用",
    })
    with pytest.raises(CatalogFailure) as blocked:
        publisher.publish(actor(ontology, "application.publish", application, DEVELOPER),
                          application, body, 2, "blocked-release")
    assert blocked.value.status_code == 409 and blocked.value.code == "REVALIDATION_REQUIRED"
    admin.dispose()
    engine.dispose()


@pytest.mark.parametrize("scenario", ["verified", "unknown", "drift", "reject"])
def test_bdd_fr41_d_original_wait_and_cp03_receipt(ontology, scenario):
    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    engine = create_engine(admin.url.set(username="senly_c03_runtime"), hide_parameters=True)
    tool_engine = create_engine(admin.url.set(username="senly_tooling"), hide_parameters=True)
    source = seed_registered_source(ontology)
    pack = ontology.client.get(f"{API_PATH}/packs/starter").json()
    result = ontology.client.post(f"{API_PATH}/packs/import", json={
        "pack": pack, "source_mapping": {"inventory": str(source)},
    })
    assert result.status_code == 201, result.text
    batch_type = next(entry for entry in result.json() if entry["code"] == "StockBatch")
    batch, approver, application, manifest = (uuid4() for _ in range(4))
    rule, tool = configuration(ontology, admin, source, approver)
    now = datetime.now(UTC)
    snapshot = {
        "object_type_id": batch_type["object_type_id"], "source_version": "1",
        "store_scope_id": None,
        "legal_scope_id": None, "properties": {"batch_id": str(batch)},
        "valid_from": (now - timedelta(seconds=3)).isoformat(),
    }
    source_path = f"{API_PATH}/sources/{source}/objects/{batch}"
    assert ontology.client.put(source_path, json=snapshot).status_code == 204
    admission = Admission(application, manifest, INPUT, "SIMULATED-inventory-hold", (
        NodeDefinition("hold", action=ActionPublication(rule, source), queue="ontology-stage"),
    ), BusinessState(authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
                     evidence_refs=[], not_applicable_reason="SIMULATED inventory hold"))
    provider = InventoryManifest({manifest: admission})
    results = ResultStore(
        runtime_schemas(), {"urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0"},
    )
    runs = RunService(StreamStore(engine, results, timedelta(hours=1)), provider, mode="SIMULATED")
    run = runs.create(actor(ontology, "application.run", application, DEVELOPER), CreateRunRequest(
        application_id=application, manifest_id=manifest, purpose="SIMULATED-FR41",
        input=RunInput3(text="核验库存异常", resource_ids=[], variables={"batch_id": str(batch)}),
        deadline_at=now + timedelta(minutes=10),
    ), "ontology-hold")
    scope = RunScope(ontology.environment_id, ontology.organization_id, run.run_id)
    runs.activate(scope, int(run.version), authorized=True)
    lease = runs.claim_step(scope, "ontology-stage", uuid4(), 60)
    assert lease is not None
    with engine.begin() as connection:
        set_scope(connection, scope)
        staged = stage_proposal(
            connection, runs, actor(ontology, "action.stage", batch, DEVELOPER), lease,
            StageOntologyActionInput(action_type_ref="HoldStockBatch", target_object_id=batch,
                                     expected_version="1", parameters={"reason": "库存异常"},
                                     reason="核对冻结"))

    def read_proposal():
        with engine.begin() as connection:
            set_scope(connection, scope)
            return proposal_view(connection.execute(text("""
                SELECT * FROM ontology.action_proposal WHERE proposal_id=:proposal
            """), {"proposal": staged.proposal_id}).mappings().one())

    before = read_proposal()
    assert before.state.value == "ApprovalPending" and before.wait_id is not None
    with engine.begin() as connection:
        set_scope(connection, scope)
        assert runs.stream.snapshot(connection, scope).run.execution_state.value == "WaitingHuman"
    if scenario == "drift":
        updated = ontology.client.put(
            source_path, json=snapshot | {"source_version": "2", "valid_from": now.isoformat()},
        )
        assert updated.status_code == 204
    approval = actor(ontology, "wait.decide", before.wait_id, approver)
    decision = WaitDecisionInput(
        decision=WaitDecision1(kind=Kind1.REJECT if scenario == "reject" else Kind1.APPROVE),
        parameter_hash=before.params_digest, expected_version="1", evidence_refs=[],
    )
    if scenario == "reject":
        with pytest.raises(OntologyFailure) as missing:
            runs.decide_wait(approval, before.wait_id, decision, "empty-reason")
        assert missing.value.status_code == 422
        assert read_proposal().state.value == "ApprovalPending"
    runs.decide_wait(approval, before.wait_id, decision, "ontology-decision",
                     decision_reason="批次待人工确认" if scenario == "reject" else None)

    source_app = FastAPI()
    receipts = []

    @source_app.post("/inventory/hold")
    async def receive_hold(request: Request):
        assert request.headers["If-Match"] == '"1"'
        assert request.headers["Idempotency-Key"] == staged.business_key
        assert await request.json() == {"reason": "库存异常"}
        receipt = {
            "source_receipt_ref": str(uuid4()), "source_state": "Held", "source_version": "1",
        }
        receipts.append(receipt)
        if scenario == "unknown":
            return JSONResponse({"code": "SIMULATED_SOURCE_TIMEOUT"}, status_code=504)
        return receipt

    policies = SimulatedRetentionPolicySource((RetentionPolicy(
        environment_id=ontology.environment_id, organization_id=ontology.organization_id,
        retention_policy_id=uuid4(), source_ref="SIMULATED-FR41",
        valid_from=now - timedelta(minutes=1), valid_until=now + timedelta(hours=1),
    ),))
    tooling = Tooling(tool_engine, AuditStore(schemas()), policies, source_app.openapi,
                      ApplicationTransport(source_app), "SIMULATED")
    dispatcher = OntologyDispatch(runs, tooling)
    tool_context = actor(ontology, "tool.invoke", tool, approver)
    approved = read_proposal()
    if scenario in {"drift", "reject"}:
        assert approved.state.value == ("Failed" if scenario == "drift" else "Rejected")
        assert approved.cp03_action_id is None and not receipts
    else:
        assert approved.state.value == "Approved"
        if scenario == "verified":
            worker = actor(ontology, "ontology.dispatch", ontology.organization_id, approver)
            assert asyncio.run(dispatcher.dispatch_pending(
                worker, lambda resource: tool_context, {},
            ))
        else:
            asyncio.run(dispatcher.dispatch(approved, approval, lambda resource: tool_context, {}))
        asyncio.run(dispatcher.dispatch(approved, approval, lambda resource: tool_context, {}))
        result = read_proposal()
        assert result.state.value == ("Unknown" if scenario == "unknown" else "Verified")
        assert result.cp03_action_id is not None and len(receipts) == 1
        if scenario == "unknown":
            found = dispatcher.query_action(result, approval)
            assert found.state.value == "Unknown" and len(receipts) == 1
        else:
            assert result.source_receipt_ref == receipts[0]["source_receipt_ref"]
            with engine.begin() as connection:
                set_scope(connection, scope)
                result = runs.stream.snapshot(connection, scope)
                assert result.run.execution_state.value == "Succeeded"
                actions = connection.execute(text("""
                    SELECT event->'data'->>'resource_type', event->'data'->>'object_id'
                    FROM runtime.stream_event WHERE run_id=:run
                      AND event->>'event_type'='action.updated'
                    ORDER BY sequence
                """), {"run": run.run_id}).all()
                assert actions == [("action", str(staged.proposal_id))] * 4
    admin.dispose()
    engine.dispose()
    tool_engine.dispose()


def test_proposal_business_summary_permissions_and_missing_fields(ontology):
    from fastapi.security import HTTPAuthorizationCredentials
    from senly.ontology.governance_api import governance_routes

    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    engine = create_engine(admin.url.set(username="senly_c03_runtime"), hide_parameters=True)
    source = seed_registered_source(ontology)
    pack = ontology.client.get(f"{API_PATH}/packs/starter").json()
    imported = ontology.client.post(f"{API_PATH}/packs/import", json={
        "pack": pack, "source_mapping": {"inventory": str(source)},
    })
    assert imported.status_code == 201, imported.text
    types_by_code = {entry["code"]: entry for entry in imported.json() if "object_type_id" in entry}
    links_by_code = {entry["code"]: entry for entry in imported.json() if "link_type_id" in entry}
    batch_type = types_by_code["StockBatch"]
    store_type = types_by_code["Store"]
    store_link_type = links_by_code["StoreStockBatch"]
    batch, store_a, approver, application, manifest = (uuid4() for _ in range(5))
    rule, _tool = configuration(ontology, admin, source, approver)
    now = datetime.now(UTC)

    for target_ref, allowed_roles in (
        ("StockBatch.unit_cost", ["finance-auditor"]),
        ("StockBatch.available_qty", ["store-operator", "finance-auditor"]),
    ):
        assert ontology.client.post(f"{API_PATH}/markings", json={
            "marking_id": str(uuid4()),
            "environment_id": str(ontology.environment_id),
            "organization_id": str(ontology.organization_id),
            "target_scope": "PROPERTY",
            "target_ref": target_ref,
            "allowed_roles": allowed_roles,
            "deny_policy": "REDACT_FIELD",
            "version": "1",
        }).status_code == 201

    assert ontology.client.put(f"{API_PATH}/sources/{source}/objects/{store_a}", json={
        "object_type_id": store_type["object_type_id"], "source_version": "1",
        "store_scope_id": str(store_a), "legal_scope_id": None,
        "properties": {"store_id": str(store_a)},
        "valid_from": (now - timedelta(seconds=5)).isoformat(),
    }).status_code == 204
    assert ontology.client.put(f"{API_PATH}/sources/{source}/objects/{batch}", json={
        "object_type_id": batch_type["object_type_id"], "source_version": "1",
        "store_scope_id": str(store_a), "legal_scope_id": None,
        "properties": {
            "batch_id": str(batch), "product_code": "RX-AMOX-500",
            "expires_on": "2027-06-30", "available_qty": "120", "unit_cost": "18.50",
        },
        "valid_from": (now - timedelta(seconds=3)).isoformat(),
    }).status_code == 204
    assert ontology.client.post(f"{API_PATH}/sources/{source}/links", json={
        "source_object_id": str(store_a), "source_version": "1",
        "link_type_id": store_link_type["link_type_id"],
        "target_object_id": str(batch), "target_version": "1",
    }).status_code == 204

    with admin.begin() as conn:
        conn.execute(text("""
            INSERT INTO identity.principal(environment_id, principal_id, issuer, subject, kind,
                display_name, status, enabled, authentication_version, tokens_valid_after,
                allowed_client_ids, policy_version, delegations)
            VALUES (:env, :pid, 'urn:senly:simulated', :subj, 'EMPLOYEE',
                'SIMULATED Developer', 'Active', true, 1, now(), ARRAY['simulated-web'], 1, '[]')
            ON CONFLICT DO NOTHING
        """), {"env": ontology.environment_id, "pid": DEVELOPER, "subj": str(DEVELOPER)})
        for role_action, resource_id in (
            ("ontology.role.store-operator", ontology.organization_id),
            ("ontology.store.read", store_a),
        ):
            conn.execute(text("""
                INSERT INTO identity.resource_grant(
                    environment_id, grant_id, principal_id, organization_id,
                    resource_id, approval_ref, action, purpose, valid_from, valid_until)
                VALUES (:env, :grant, :principal, :org, :res, :approval, :action,
                    'SIMULATED-FR41', now()-interval '1 minute', now()+interval '1 hour')
            """), {
                "env": ontology.environment_id, "grant": uuid4(), "principal": DEVELOPER,
                "org": ontology.organization_id, "res": resource_id, "approval": uuid4(),
                "action": role_action,
            })

    admission = Admission(application, manifest, INPUT, "SIMULATED-inventory-hold", (
        NodeDefinition("hold", action=ActionPublication(rule, source), queue="ontology-stage"),
    ), BusinessState(authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
                     evidence_refs=[], not_applicable_reason="SIMULATED inventory hold"))
    provider = InventoryManifest({manifest: admission})
    results = ResultStore(
        runtime_schemas(), {"urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0"},
    )
    runs = RunService(StreamStore(engine, results, timedelta(hours=1)), provider, mode="SIMULATED")
    run = runs.create(actor(ontology, "application.run", application, DEVELOPER), CreateRunRequest(
        application_id=application, manifest_id=manifest, purpose="SIMULATED-FR41",
        input=RunInput3(
            text="核验业务后果说明", resource_ids=[], variables={"batch_id": str(batch)},
        ),
        deadline_at=now + timedelta(minutes=10),
    ), "ontology-hold")
    scope = RunScope(ontology.environment_id, ontology.organization_id, run.run_id)
    runs.activate(scope, int(run.version), authorized=True)
    lease = runs.claim_step(scope, "ontology-stage", uuid4(), 60)
    assert lease is not None
    with engine.begin() as connection:
        set_scope(connection, scope)
        staged = stage_proposal(
            connection, runs, actor(ontology, "action.stage", batch, DEVELOPER), lease,
            StageOntologyActionInput(
                action_type_ref="HoldStockBatch", target_object_id=batch,
                expected_version="1", parameters={"reason": "近效期暂扣"}, reason="核对暂扣",
            ),
        )

    other_principal = uuid4()
    with admin.begin() as conn:
        for pid, display in (
            (approver, "SIMULATED Approver"), (other_principal, "SIMULATED Finance"),
        ):
            conn.execute(text("""
                INSERT INTO identity.principal(environment_id, principal_id, issuer, subject, kind,
                    display_name, status, enabled, authentication_version, tokens_valid_after,
                    allowed_client_ids, policy_version, delegations)
                VALUES (:env, :pid, 'urn:senly:simulated', :subj, 'EMPLOYEE',
                    :name, 'Active', true, 1, now(), ARRAY['simulated-web'], 1, '[]')
                ON CONFLICT DO NOTHING
            """), {
                "env": ontology.environment_id, "pid": pid, "subj": str(pid), "name": display,
            })
        for principal, action_name, res_id in (
            (approver, "ontology.role.store-operator", ontology.organization_id),
            (approver, "ontology.store.read", store_a),
            (other_principal, "ontology.role.finance-auditor", ontology.organization_id),
            (other_principal, "ontology.store.read", store_a),
        ):
            conn.execute(text("""
                INSERT INTO identity.resource_grant(
                    environment_id, grant_id, principal_id, organization_id,
                    resource_id, approval_ref, action, purpose, valid_from, valid_until)
                VALUES (:env, :grant, :principal, :org, :res, :approval, :action,
                    'SIMULATED-FR41', now()-interval '1 minute', now()+interval '1 hour')
            """), {
                "env": ontology.environment_id, "grant": uuid4(), "principal": principal,
                "org": ontology.organization_id, "res": res_id, "approval": uuid4(),
                "action": action_name,
            })

    summary_app = FastAPI()

    def auth_summary(
        request: Request, _cred: HTTPAuthorizationCredentials | None, res: UUID, action: str,
    ) -> TrustedExecutionContext:
        mode = request.headers.get("X-Simulated-Role", "store")
        principal_id = approver
        if mode == "finance":
            with admin.begin() as conn:
                conn.execute(text("""
                    UPDATE identity.resource_grant
                    SET action = 'ontology.role.finance-auditor'
                    WHERE environment_id = :env AND organization_id = :org
                      AND principal_id = :pid AND action LIKE 'ontology.role.%'
                """), {
                    "env": ontology.environment_id,
                    "org": ontology.organization_id,
                    "pid": approver,
                })
        elif mode == "no-store":
            with admin.begin() as conn:
                conn.execute(text("""
                    UPDATE identity.resource_grant
                    SET revoked_at = now()
                    WHERE environment_id = :env AND organization_id = :org
                      AND principal_id = :pid AND action = 'ontology.store.read'
                """), {
                    "env": ontology.environment_id,
                    "org": ontology.organization_id,
                    "pid": approver,
                })
        return actor(ontology, action, res, principal_id)

    summary_app.include_router(governance_routes(ontology.engine, auth_summary))
    from starlette.testclient import TestClient

    with TestClient(summary_app) as client:
        store_detail = client.get(
            f"/api/v1/ontology/proposals/{staged.proposal_id}",
            headers={"X-Simulated-Role": "store"},
        )
        assert store_detail.status_code == 200, store_detail.text
        body = store_detail.json()
        summary = body["business_summary"]
        assert summary["action_label"] == "暂扣库存批次"
        assert summary["approve_button_label"] == "批准暂扣此批次"
        assert summary["object_type_name"] == "库存批次"
        assert str(store_a) in summary["store_display"]
        assert "RX-AMOX-500" in summary["batch_display"]
        assert summary["quantity"] is None and summary["unit"] is None
        assert summary["redacted_fields"] == ["unit_cost"]
        assert any(
            f["field"] == "available_qty" and f["unit"] == "盒"
            for f in summary["visible_fields"]
        )

        with admin.begin() as conn:
            conn.execute(text("""
                UPDATE ontology.action_proposal
                SET parameters = CAST(:params AS jsonb)
                WHERE environment_id = :env AND organization_id = :org AND proposal_id = :pid
            """), {
                "env": ontology.environment_id, "org": ontology.organization_id,
                "pid": staged.proposal_id,
                "params": json.dumps({
                    "reason": "近效期暂扣",
                    "unit_cost": "18.50",
                    "nested": {"unit_cost": "18.50", "note": "门店核查"},
                }),
            })
        nested_store = client.get(
            f"/api/v1/ontology/proposals/{staged.proposal_id}",
            headers={"X-Simulated-Role": "store"},
        ).json()["proposal"]["parameters"]
        assert nested_store["unit_cost"] == "[已按权限脱敏]"
        assert nested_store["nested"]["unit_cost"] == "[已按权限脱敏]"
        assert nested_store["nested"]["note"] == "门店核查"

        finance_detail = client.get(
            f"/api/v1/ontology/proposals/{staged.proposal_id}",
            headers={"X-Simulated-Role": "finance"},
        )
        assert finance_detail.status_code == 200
        fin_params = finance_detail.json()["proposal"]["parameters"]
        assert fin_params["unit_cost"] == "18.50"
        assert fin_params["nested"]["unit_cost"] == "18.50"
        fin_summary = finance_detail.json()["business_summary"]
        assert fin_summary["redacted_fields"] == []
        assert any(
            f["field"] == "unit_cost" and f["value"] == "18.50"
            for f in fin_summary["visible_fields"]
        )

        restricted_detail = client.get(
            f"/api/v1/ontology/proposals/{staged.proposal_id}",
            headers={"X-Simulated-Role": "no-store"},
        )
        assert restricted_detail.status_code == 200
        rest_summary = restricted_detail.json()["business_summary"]
        assert rest_summary["object_access"] == "RESTRICTED"
        assert rest_summary["visible_fields"] == []
        assert rest_summary["store_display"] is None
        assert rest_summary["quantity"] is None and rest_summary["unit"] is None

        with admin.begin() as conn:
            conn.execute(text("""
                UPDATE ontology.action_proposal
                SET parameters = CAST(:params AS jsonb), staged_source_version = 99
                WHERE environment_id = :env AND organization_id = :org AND proposal_id = :pid
            """), {
                "env": ontology.environment_id, "org": ontology.organization_id,
                "pid": staged.proposal_id,
                "params": json.dumps({
                    "reason": "近效期暂扣",
                    "unit_cost": "18.50",
                    "nested": {"unit_cost": "18.50", "note": "门店核查"},
                }),
            })
        summary_app.state.ontology_dispatch_background = True
        summary_app.state.decide_registered_wait = (
            lambda _req, wait_id, wait_body, key, reason=None: runs.decide_wait(
                actor(ontology, "wait.decide", wait_id, approver),
                wait_id, wait_body, key, decision_reason=reason,
            )
        )
        prop_version = restricted_detail.json()["proposal"]["version"]
        decided = client.post(
            f"/api/v1/ontology/proposals/{staged.proposal_id}/decision",
            headers={
                "X-Simulated-Role": "no-store",
                "If-Match": f'"{prop_version}"',
                "Idempotency-Key": "s010-sanitized-decision",
            },
            json={
                "decision": "Rejected",
                "expected_version": prop_version,
                "reason": "核验脱敏写回",
            },
        )
        assert decided.status_code == 200, decided.text
        decided_params = decided.json()["parameters"]
        assert decided_params["unit_cost"] == "[已按权限脱敏]"
        assert decided_params["nested"] == "[已按权限脱敏]"

    admin.dispose()
    engine.dispose()

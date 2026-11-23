import os
import time
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import SecretStr
from senly.assets.revisions import AssetService
from senly.contracts.core_models import Kind
from senly.contracts.data_models import ActionDefinition, DataDefinitionBinding
from senly.contracts.signing import parameter_digest
from senly.data.service import seed_reference_data as seed_data
from senly.governance.audit import AuditStore
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    ServiceOwnership,
    TrustedExecutionContext,
)
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.identity.service import IdentityService
from senly.ontology.api import install_ontology
from senly.ontology.models import ActionRuleInput
from senly.ontology.rule_validation import RuleValidationScheduler
from senly.ontology.rule_validation_worker import VERIFY_ACTION, RuleValidationWorker
from senly.ontology.service import OntologyService
from senly.tooling.service import seed_reference_data as seed_tools
from sqlalchemy import create_engine, text
from starlette.testclient import TestClient
from test_asset_revisions import create_revision, grant_permissions, publish_revision

from tests.acceptance.group9_support import schemas
from tests.security.test_request_identity import IdentityEnvironment


@pytest.mark.parametrize("schedule,expires", [(False, False), (True, False), (True, True)])
def test_rule_validation_profile_binds_published_sample_set(
    environment: IdentityEnvironment, asset_client: TestClient, schedule: bool, expires: bool,
) -> None:
    identity = environment.identity
    organization = identity.memberships[0].organization_id
    scope = str(organization)
    owner = identity.principal.principal_id
    now = datetime.now(UTC)
    rule_authority = TrustedExecutionContext(
        environment_id=identity.environment_id, organization_id=organization,
        resource_id=organization, action="business_rule.create", purpose="SIMULATED-FR31",
        initiator_id=owner, executor_id=owner, department_id=None, responsible_employee_id=None,
        cost_center_id=None, budget_scope_id=None, delegation_id=None, delegation_approval_ref=None,
        grant_id=uuid4(), approval_ref=uuid4(), policy_version="1", initiator_policy_version="1",
        checked_at=now,
    )
    policy = RetentionPolicy(
        environment_id=identity.environment_id, organization_id=organization,
        retention_policy_id=uuid4(), source_ref="SIMULATED规则验证保留依据",
        valid_from=now - timedelta(days=1), valid_until=now + timedelta(days=1),
    )
    engine = create_engine(os.environ["SENLY_FR29_DATABASE_URL"], hide_parameters=True)
    audit = AuditStore(schemas())
    policies = SimulatedRetentionPolicySource((policy,))
    ontology = OntologyService(engine, audit, policies)
    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    seed_data(admin, identity.environment_id, organization, actor_id=owner)
    seed_tools(admin, identity.environment_id, organization, actor_id=owner,
               audit=audit, policies=policies)
    with admin.connect() as connection:
        parameters = {"env": str(identity.environment_id), "org": scope}
        source_id = connection.execute(text("""
            SELECT resource_id FROM data.source_connection
            WHERE environment_id=:env AND organization_id=:org AND source_id='SRC-INV'
        """), parameters).scalar_one()
        tool_id, tool_revision = connection.execute(text("""
            SELECT resource_id, revision FROM tooling.tool
            WHERE environment_id=:env AND organization_id=:org AND tool_id='TOOL-REPLENISH'
        """), parameters).one()
    admin.dispose()
    schema = "urn:senly:lld:tools:1.0.0#/$defs/"
    rule = ActionRuleInput(definition=ActionDefinition(
        kind="ACTION", name="库存补货条件", description="根据原库存证据核对补货条件",
        allowed_subject_policy_ref=uuid4(),
        current_state_schema_ref=schema + "BusinessObjectResult",
        parameter_schema_ref=schema + "PrepareActionInput", precondition_ref=uuid4(),
        approval_policy_ref=uuid4(), idempotency_policy_ref=uuid4(),
        business_key_schema_ref="urn:senly:lld:shared:1.0.0#/$defs/UUID",
        tool_binding=DataDefinitionBinding(resource_id=tool_id, revision=str(tool_revision)),
        source_id=source_id, completion_evidence_schema_ref=schema + "ActionResult",
        scope_ref=organization, owner_id=owner,
    ))
    draft = ontology.create_rule(rule_authority, rule, "rule-validation-candidate")
    rule_id = draft.rule_id
    app = cast(FastAPI, asset_client.app)
    auth = cast(IdentityService, app.state.identity_service)
    if schedule:
        def authorize_rule(
            request: Request, resource: UUID, action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            caller = auth.authenticate(request, credentials)
            return caller, auth.authorize(caller, AccessRequest(
                environment_id=identity.environment_id, organization_id=organization,
                resource_id=resource, action=action, purpose="SIMULATED-FR31",
            ))

        service = cast(AssetService, app.state.asset_service)
        scheduler = RuleValidationScheduler.simulated(
            engine,
            service,
            organization,
            deadline=timedelta(seconds=5) if expires else timedelta(minutes=5),
        )
        install_ontology(
            app, engine=engine, audit=audit, policies=policies, authorize=authorize_rule,
            validation=scheduler,
        )
    sample = {
        "kind": "RULE_VALIDATION_SAMPLE_SET",
        "rule_id": rule_id,
        "rule_revision": draft.version,
        "purpose": "SIMULATED-FR31",
        "scope_ref": scope,
        "sample_refs": [f"urn:senly:sample:{uuid4()}"],
        "source_versions": [{
            "source_id": str(source_id), "source_version": "SIMULATED-20261121",
            "order_policy_ref": str(uuid4()),
        }],
    }
    headers, sample_revision, sample_content = create_revision(
        environment, asset_client,
        {"kind": sample["kind"], "schema_version": "1.0.0", "content": sample},
    )
    profile = {
        "kind": "RULE_VALIDATION_PROFILE",
        "rule_id": rule_id,
        "rule_revision": draft.version,
        "definition_sha256": parameter_digest(rule.definition.model_dump(mode="json")),
        "purpose": sample["purpose"],
        "scope_ref": scope,
        "sample_set_ref": sample_revision["asset_revision_id"],
        "sample_set_checksum": sample_content["checksum"],
        "required_checks": ["tool_binding", "source_state", "original_approval", "preconditions"],
    }
    _, candidate, _ = create_revision(
        environment, asset_client,
        {"kind": profile["kind"], "schema_version": "1.0.0", "content": profile},
    )
    profile_path = "/api/v1/asset-revisions/" + candidate["asset_revision_id"]
    dependencies = [{"resource_id": sample_revision["asset_id"], "version": "1"}]
    grant_permissions(environment, UUID(sample_revision["asset_id"]), ("asset_revision.read",))

    def validate(path: str, declared: list[dict[str, str]]):
        return asset_client.post(
            path + "/validate", json={"revision": "1", "dependency_versions": declared},
            headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
        )

    before = validate(profile_path, dependencies)
    assert before.status_code == 409, before.text
    publish_revision(asset_client, headers, sample_revision)
    unbound = validate(profile_path, [])
    assert unbound.status_code == 409, unbound.text
    assert unbound.json()["code"] == "RULE_SAMPLE_DEPENDENCY_REQUIRED"
    unauthorized = validate(profile_path, dependencies)
    assert unauthorized.status_code == 403, unauthorized.text
    grant_permissions(environment, UUID(rule_id), ("business_rule.read",))
    _, invalid, _ = create_revision(
        environment, asset_client,
        {"kind": profile["kind"], "schema_version": "1.0.0",
         "content": {**profile, "rule_revision": "3"}},
    )
    wrong = validate("/api/v1/asset-revisions/" + invalid["asset_revision_id"], dependencies)
    assert wrong.status_code == 409, wrong.text
    assert wrong.json()["code"] == "RULE_SAMPLE_BINDING_CHANGED"
    _, changed_digest, _ = create_revision(
        environment, asset_client,
        {"kind": profile["kind"], "schema_version": "1.0.0",
         "content": {**profile, "definition_sha256": "0" * 64}},
    )
    mismatched = validate(
        "/api/v1/asset-revisions/" + changed_digest["asset_revision_id"], dependencies
    )
    assert mismatched.status_code == 409, mismatched.text
    assert mismatched.json()["code"] == "RULE_PROFILE_RULE_CHANGED"

    published = publish_revision(asset_client, headers, candidate, dependencies)
    actual = asset_client.get(profile_path + "/content", headers=headers)
    assert actual.status_code == 200, actual.text
    assert actual.json()["content"]["content"] == profile
    if schedule:
        grant_permissions(environment, UUID(rule_id), ("business_rule.validate",))
        base = f"/api/v1/rules/{rule_id}/validate"
        command = {
            "revision": draft.version, "profile_id": published["asset_revision_id"],
            "sample_set_ref": sample_revision["asset_revision_id"],
            "reason": "核对原库存和工具版本",
        }
        write = {**headers, "If-Match": '"1"', "Idempotency-Key": str(uuid4())}
        stale_request = asset_client.post(base, json=command, headers={**write, "If-Match": '"2"'})
        assert stale_request.status_code == 409, stale_request.text
        wrong_sample = asset_client.post(
            base, json={**command, "sample_set_ref": command["profile_id"]}, headers=write
        )
        assert wrong_sample.status_code == 409, wrong_sample.text
        assert wrong_sample.json()["code"] == "RULE_VALIDATION_INPUT_CHANGED"
        accepted = asset_client.post(base, json=command, headers=write)
        assert accepted.status_code == 202, accepted.text
        pending = accepted.json()
        assert pending["status"] == "Validating"
        assert pending["validation_ref"] is None
        receipt = asset_client.get(pending["operation_result_ref"], headers=headers)
        assert receipt.status_code == 200, receipt.text
        proof = receipt.json()
        assert proof["resource_id"] == rule_id
        assert proof["profile_id"] == published["asset_revision_id"]
        assert proof["state"] == "NOT_RUN"
        assert proof["validated_at"] is None
        assert all(check["state"] == "NOT_RUN" for check in proof["checks"])
        replay = asset_client.post(base, json=command, headers=write)
        assert replay.status_code == 202, replay.text
        assert replay.json() == pending
        duplicate = asset_client.post(base, json=command,
                                      headers={**write, "Idempotency-Key": str(uuid4())})
        assert duplicate.status_code == 409, duplicate.text
        with engine.begin() as connection:
            connection.execute(text("""
                SELECT set_config('senly.environment_id',:env,true),
                       set_config('senly.organization_id',:org,true)
            """), {"env": str(identity.environment_id), "org": scope})
            scheduled = connection.execute(text("""
                SELECT j.queue,j.status,r.input,q.result,s.node_key,r.deadline_at
                FROM ontology.rule_validation_request q
                JOIN runtime.run r USING(environment_id,organization_id,run_id)
                JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id)
                JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id,job_id)
                WHERE q.rule_id=:rule
            """), {"rule": UUID(rule_id)}).one()
        assert scheduled.queue == scheduled.node_key == "rule-validation"
        assert scheduled.status == "Ready"
        assert scheduled.result == proof
        variables = scheduled.input["variables"]
        assert variables["request"] == command
        assert variables["definition_sha256"] == profile["definition_sha256"]
        assert variables["profile_checksum"] == actual.json()["content"]["checksum"]
        assert variables["sample_set_checksum"] == sample_content["checksum"]
        grant_permissions(environment, organization, (VERIFY_ACTION,))
        grant_permissions(environment, tool_id, ("tool.read",))
        grant_permissions(environment, source_id, ("source_connection.read",))
        current = environment.identity
        worker_record = current.model_copy(update={
            "subject": str(uuid4()),
            "principal": current.principal.model_copy(update={
                "principal_id": uuid4(), "kind": Kind.SERVICE,
            }),
            "memberships": (),
            "grants": tuple(grant.model_copy(update={"grant_id": uuid4()})
                            for grant in current.grants),
            "service_ownership": ServiceOwnership(
                organization_id=organization, department_id=uuid4(), responsible_employee_id=owner,
                cost_center_id=uuid4(), budget_scope_id=uuid4(), purpose="SIMULATED-FR31",
                valid_from=now - timedelta(minutes=1), valid_until=now + timedelta(hours=1),
                approval_ref=uuid4(),
            ),
        })
        environment.store.put_identity(worker_record)
        worker_identity = auth.authenticate_service_token(SecretStr(
            environment.token(sub=worker_record.subject)
        ))
        worker_scope = auth.authorize(worker_identity, AccessRequest(
            environment_id=identity.environment_id, organization_id=organization,
            resource_id=organization, action=VERIFY_ACTION, purpose="SIMULATED-FR31",
        ))

        from sqlalchemy.engine import Connection

        def worker_authorize(
            connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
        ) -> TrustedExecutionContext:
            return auth.authorize(worker_identity, AccessRequest(
                environment_id=context.environment_id, organization_id=context.organization_id,
                resource_id=resource, action=action, purpose=context.purpose,
            ))

        runtime = create_engine(os.environ["SENLY_RUNTIME_DATABASE_URL"], hide_parameters=True)
        scheduler = RuleValidationScheduler.simulated(
            runtime, AssetService(runtime, schemas(), worker_authorize), organization
        )
        worker = RuleValidationWorker(scheduler, OntologyService(runtime, audit, policies), auth)
        employee = auth.authenticate(
            Request({"type": "http", "headers": []}),
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
        )
        employee_scope = auth.authorize(employee, AccessRequest(
            environment_id=identity.environment_id, organization_id=organization,
            resource_id=organization, action=VERIFY_ACTION, purpose="SIMULATED-FR31",
        ))
        with pytest.raises(IdentityFailure) as denied:
            worker.run_once(employee_scope, employee, uuid4())
        assert denied.value.code == "RULE_VALIDATION_WORKER_REQUIRED"
        if expires:
            time.sleep(max(0, (scheduled.deadline_at - datetime.now(UTC)).total_seconds()) + 0.05)
            assert worker.run_once(worker_scope, worker_identity, uuid4()) is True
            assert worker.run_once(worker_scope, worker_identity, uuid4()) is False
            finished = asset_client.get(pending["operation_result_ref"], headers=headers)
            assert finished.status_code == 200, finished.text
            result = finished.json()
            assert result["state"] == "Failed" and result["run_id"] == proof["run_id"]
            assert result["error"]["code"] == "RULE_VALIDATION_EXPIRED"
            assert result["checks"] == proof["checks"]
            with engine.begin() as connection:
                connection.execute(text("""
                    SELECT set_config('senly.environment_id',:env,true),
                           set_config('senly.organization_id',:org,true)
                """), {"env": str(identity.environment_id), "org": scope})
                terminal = connection.execute(text("""
                    SELECT j.status AS job_status,r.status AS run_status
                    FROM ontology.rule_validation_request q
                    JOIN runtime.run r USING(environment_id,organization_id,run_id)
                    JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id,job_id)
                    WHERE q.rule_id=:rule
                """), {"rule": UUID(rule_id)}).one()
            assert (terminal.job_status, terminal.run_status) == ("Cancelled", "Expired")
            restarted = asset_client.post(base, json=command,
                                          headers={**write, "Idempotency-Key": str(uuid4())})
            assert restarted.status_code == 202, restarted.text
            assert restarted.json()["operation_result_ref"] != pending["operation_result_ref"]
            runtime.dispose()
            engine.dispose()
            return
        assert worker.run_once(worker_scope, worker_identity, uuid4()) is True
        assert worker.run_once(worker_scope, worker_identity, uuid4()) is False
        runtime.dispose()
        finished = asset_client.get(pending["operation_result_ref"], headers=headers)
        assert finished.status_code == 200, finished.text
        result = finished.json()
        assert result["state"] == "Failed" and result["run_id"] == proof["run_id"]
        checks = {entry["check_key"]: entry for entry in result["checks"]}
        assert checks["tool_binding"]["state"] == "Passed"
        assert checks["original_approval"]["state"] == "NOT_RUN"
        assert checks["original_approval"]["error"]["code"] == "RULE_APPROVAL_EVIDENCE_UNAVAILABLE"
        with engine.begin() as connection:
            connection.execute(text("""
                SELECT set_config('senly.environment_id',:env,true),
                       set_config('senly.organization_id',:org,true)
            """), {"env": str(identity.environment_id), "org": scope})
            terminal = connection.execute(text("""
                SELECT j.status AS job_status,r.status AS run_status,q.result AS intake,
                       output.content AS verification
                FROM ontology.rule_validation_request q
                JOIN runtime.run r USING(environment_id,organization_id,run_id)
                JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id,job_id)
                JOIN ontology.rule_validation_result v
                    USING(environment_id,organization_id,operation_id,run_id,step_id)
                JOIN runtime.result output
                    ON (output.environment_id,output.organization_id,output.run_id,
                        output.resource_type,output.object_id,output.version,output.result_ref)
                     = (v.environment_id,v.organization_id,v.run_id,v.output_type,v.step_id,
                        v.output_version,v.result_ref)
                WHERE q.rule_id=:rule
            """), {"rule": UUID(rule_id)}).one()
        assert (terminal.job_status, terminal.run_status) == ("Completed", "Succeeded")
        assert terminal.intake == proof
        assert terminal.verification == result
        engine.dispose()
        return
    revised = ontology.patch_rule(
        rule_authority.model_copy(update={"action": "business_rule.update_draft",
                                          "resource_id": UUID(rule_id)}),
        rule_id, ActionRuleInput(definition=rule.definition.model_copy(
            update={"description": "新库存条件"}
        )),
        draft.version,
    )
    engine.dispose()
    assert revised.version == "2"
    stale = asset_client.get(profile_path + "/content", headers=headers)
    assert stale.status_code == 409, stale.text
    assert stale.json()["code"] == "RULE_PROFILE_RULE_CHANGED"
    disabled = asset_client.post(
        "/api/v1/asset-revisions/" + sample_revision["asset_revision_id"] + "/disable",
        json={"revision": "1", "reason": "停止使用样本集合",
              "effective_at": datetime.now(UTC).isoformat(),
              "open_work_snapshot_ref": str(uuid4()), "handoff_ref": None},
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"5"'},
    )
    assert disabled.status_code == 200, disabled.text
    assert asset_client.get(profile_path + "/content", headers=headers).status_code == 409
    history = asset_client.get(profile_path, headers=headers)
    assert history.status_code == 200, history.text
    assert history.json()["checksum"] == published["checksum"]

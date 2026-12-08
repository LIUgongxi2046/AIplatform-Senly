import os
import socket
import subprocess
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from threading import Thread
from uuid import UUID, uuid4

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from joserfc.jwk import RSAKey
from senly.contracts.governance_upgrade_models import (
    FinalStatus,
    HarnessProfileRevision,
    HookDecision,
    HookMountPoint,
    Scope,
    TrajectoryStepObservation,
)
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.harness.api import COLLECTION, harness_routes
from senly.harness.hooks import HookRule
from senly.harness.isolation import SimulatedIsolation, SimulatedSandboxJobs
from senly.harness.ledger import HookLedger
from senly.harness.store import (
    HarnessStore,
    hooks,
    online_rules,
    profiles,
    sandboxes,
    scoped_transaction,
    view,
)
from senly.harness.trajectory import store_terminal_snapshot
from senly.identity.application import create_application
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.service import IdentityService
from senly.identity.simulation_environment import IdentityEnvironment, create_environment
from senly.runtime.results import RunScope
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from deploy.simulation_run_scenario import actor, scenario

BASE = "/api/v1/harness"


@dataclass(frozen=True)
class HttpScenario:
    app: FastAPI
    profile_id: UUID
    policy_id: UUID
    organization_id: UUID
    authorization: str = field(repr=False)


def seed_run_evidence(
    admin: Engine, restricted: Engine, scope: TrustedExecutionContext, profile_id: UUID,
    policy_id: UUID, sandbox: SimulatedSandboxJobs,
) -> None:
    service, _, _, original = scenario()
    context = scope.model_copy(update={
        "resource_id": original.application_id, "action": "application.run",
    })
    request = original.model_copy(update={"purpose": scope.purpose})
    run = service.create(context, request, "SIMULATED-FR40-trajectory")
    run_scope = RunScope(scope.environment_id, scope.organization_id, run.run_id)
    service.activate(run_scope, int(run.version), authorized=True)
    with scoped_transaction(admin, context) as connection:
        step_id, queue = connection.execute(text(
            "SELECT step_id,queue FROM runtime.job WHERE run_id=:run_id",
        ), {"run_id": run.run_id}).one()
        profile = view(HarnessProfileRevision, connection.execute(
            profiles.select().where(profiles.c.profile_id == profile_id),
        ).mappings().one())
    lease = service.claim_step(run_scope, queue, uuid4(), 60)
    assert lease is not None
    ledger = HookLedger(AuditStore(service.results.registry))
    hook_actor = scope.model_copy(update={
        "resource_id": run.run_id, "action": "harness.hook.evaluate",
    })
    rule = HookRule(
        policy_id, 1, HookMountPoint.PreToolUse, 10, Scope.ENTERPRISE_MANDATORY, HookDecision.Deny,
        {"op": "cmp", "field": "approval.valid", "comparator": "ne", "value": True},
    )
    with scoped_transaction(restricted, hook_actor) as connection:
        ledger.record(
            connection, hook_actor, run.run_id, step_id, HookMountPoint.PreToolUse,
            (rule,), {"approval": {"valid": False}}, uuid4(),
        )
    terminal = service.fail_step(lease, lease.run_version, ErrorEnvelope(
        code="SIMULATED_INVENTORY_FAILURE", request_id=uuid4(), message="库存复核失败",
        recovery_action=RecoveryAction.READ_CURRENT, retryable=False, related_refs=[],
    ))
    assert terminal.execution_state.value == "Failed"
    sandbox_run = service.create(context, request, "SIMULATED-FR40-sandbox-evidence")
    sandbox_actor = scope.model_copy(update={
        "resource_id": sandbox_run.run_id, "action": "harness.sandbox.execute",
    })
    with scoped_transaction(admin, sandbox_actor) as connection:
        sandbox_step: UUID = connection.execute(text(
            "SELECT step_id FROM runtime.step WHERE run_id=:run_id",
        ), {"run_id": sandbox_run.run_id}).scalar_one()
    sandbox.execute(sandbox_actor, profile.sandbox_profile_id, sandbox_run.run_id, sandbox_step,
                    uuid4(), b"simulated-inventory-validation")
    with scoped_transaction(restricted, context) as connection:
        store_terminal_snapshot(
            connection, run_scope, profile, FinalStatus.Failed, 0,
            [TrajectoryStepObservation(
                step_index=1, step_id=step_id, node_name="库存复核",
                mount_point=HookMountPoint.PreToolUse, hook_decision=HookDecision.Deny,
                observation_digest=sha256(b"inventory-check").hexdigest(),
                summary="联系门店 13800138000 核对库存",
            )],
        )
    service.engine.dispose()


@contextmanager
def _identity_environment() -> Generator[IdentityEnvironment]:
    key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
    yield from create_environment(key, use_postgres=True)


@pytest.fixture
def harness_http(tmp_path: Path) -> Generator[HttpScenario]:
    with _identity_environment() as environment:
        record = environment.identity
        grant = record.grants[0]
        profile_id, policy_id, sandbox_id, rule_id = (uuid4() for _ in range(4))
        organization = grant.organization_id
        context = actor(record.environment_id, organization, record.principal.principal_id,
                        COLLECTION, "harness.read")
        context = context.model_copy(update={"purpose": grant.purpose})
        grants = tuple(grant.model_copy(update={
            "grant_id": uuid4(), "action": action, "resource_id": key,
        }) for action, key in (
            ("harness.read", COLLECTION), ("harness.profile.write", profile_id),
            ("harness.hook.manage", policy_id), ("harness.eval.manage", rule_id),
            ("harness.eval.review", COLLECTION),
        ))
        environment.store.put_identity(record.model_copy(update={
            "grants": grants, "policy_version": str(int(record.policy_version) + 1),
        }))
        admin_url = make_url(os.environ["SENLY_TEST_DATABASE_URL"])
        admin = create_engine(admin_url, hide_parameters=True)
        restricted = create_engine(admin_url.set(username="senly_harness"), hide_parameters=True)
        scope = {"organization_id": organization, "environment_id": record.environment_id}
        with scoped_transaction(admin, context) as connection:
            connection.execute(sandboxes.insert().values(
                environment_id=context.environment_id, sandbox_profile_id=sandbox_id,
                code="FR40-browser", runtime_kind="OSS07_GVISOR_PY312", image_digest="2" * 64,
                cpu_millicores=500, memory_mib=1024, network_policy="EGRESS_DENY", timeout_sec=30,
            ))
            connection.execute(profiles.insert().values(
                **scope, profile_id=profile_id, code="inventory", name="库存异常处置",
                revision="1", status="Draft", offline_gate_status="Pending", canary_pct=10,
                max_turns=6, max_tool_calls=15, max_wall_sec=300, no_progress_limit=2,
                context_token_budget=1000, sandbox_profile_id=sandbox_id,
                created_by=context.executor_id,
            ))
            connection.execute(hooks.insert().values(
                **scope, policy_id=policy_id, code="mandatory", name="库存审批",
                mount_point="PreToolUse", priority=10, scope="ENTERPRISE_MANDATORY",
                mandatory=True, decision="Deny",
                ast_json={
                    "op": "cmp", "field": "approval.valid", "comparator": "ne", "value": True,
                },
            ))
            connection.execute(online_rules.insert().values(
                **scope, rule_id=rule_id, application_id=uuid4(), sample_rate_pct=10,
                daily_token_budget=1000, budget_day=datetime.now(UTC).date(),
            ))
        sandbox = SimulatedSandboxJobs(restricted, SimulatedIsolation(tmp_path), mode="SIMULATED")
        seed_run_evidence(admin, restricted, context, profile_id, policy_id, sandbox)
        app = create_application(
            environment.settings, environment.store, environment.http_client,
            environment.secret_provider,
        )
        identity: IdentityService = app.state.identity_service

        def authorize(request: Request, resource: UUID, action: str) -> TrustedExecutionContext:
            authorization = request.headers.get("Authorization", "")
            scheme, _, token = authorization.partition(" ")
            credentials = (
                HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
                if scheme and token else None
            )
            access = AccessRequest(
                environment_id=context.environment_id, organization_id=organization,
                action=action, resource_id=resource, purpose=grant.purpose, delegation_id=None,
            )
            return identity.authorize(identity.authenticate(request, credentials), access)

        app.include_router(harness_routes(
            HarnessStore(restricted), authorize, sandbox_executor=sandbox,
        ))
        try:
            yield HttpScenario(
                app, profile_id, policy_id, organization, "Bearer " + environment.token(),
            )
        finally:
            admin.dispose()
            restricted.dispose()


def test_api_validates_if_match_and_mandatory_policy_authority(harness_http: HttpScenario) -> None:
    with TestClient(harness_http.app) as client:
        headers = {"Authorization": harness_http.authorization}
        path = f"{BASE}/profiles/{harness_http.profile_id}"
        payload = {"expected_version": "1", "max_turns": 8}
        assert client.get(f"{BASE}/profiles").status_code == 401
        assert client.patch(path, headers=headers, json=payload).status_code == 428
        rejected = client.patch(path, headers={**headers, "If-Match": "1"}, json=payload)
        assert rejected.status_code == 422
        response = client.patch(path, headers={**headers, "If-Match": '"1"'}, json=payload)
        assert response.status_code == 200 and response.headers["ETag"] == '"2"'
        conflict = client.patch(path, headers={**headers, "If-Match": '"1"'}, json=payload)
        assert conflict.status_code == 409
        assert client.get(f"{BASE}/profiles", headers=headers).json()[0]["max_turns"] == 8
        trajectory = client.get(f"{BASE}/trajectories", headers=headers)
        assert trajectory.status_code == 200
        assert trajectory.json()[0]["steps"][0]["summary"] == "联系门店 [REDACTED] 核对库存"
        assert "13800138000" not in trajectory.text
        rule = f"{BASE}/hooks/{harness_http.policy_id}"
        for url in (rule, f"{rule}/mandatory"):
            result = client.patch(url, headers={**headers, "If-Match": '"1"'},
                                  json={"expected_version": "1", "enabled": False})
            assert result.status_code == 403


def test_j09_to_j13_browser_dom(harness_http: HttpScenario) -> None:
    root = Path(__file__).resolve().parents[3]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        server = uvicorn.Server(uvicorn.Config(
            harness_http.app, access_log=False, log_level="error",
        ))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            subprocess.run(
                ["node", str(Path(__file__).with_name("browser.check.mjs"))], cwd=root, check=True,
                env={
                    **os.environ,
                    "SENLY_FR40_BROWSER_API": f"http://127.0.0.1:{listener.getsockname()[1]}",
                    "SENLY_FR40_BROWSER_PROFILE": str(harness_http.profile_id),
                    "SENLY_FR40_BROWSER_ORG": str(harness_http.organization_id),
                    "SENLY_FR40_BROWSER_AUTH": harness_http.authorization,
                }, timeout=90,
            )
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def test_offline_evaluation_search_binding_target_and_browser_ux(tmp_path: Path) -> None:
    import json

    from senly.contracts.quality_models import (
        EvaluationExecutionReport,
        EvaluationResponseKind,
        EvaluationSampleResult,
        EvaluatorKind,
        GoldenTaskSample,
        Verdict,
        VerificationItemState,
        VerificationSummary,
    )

    with _identity_environment() as environment:
        record = environment.identity
        grant = record.grants[0]
        organization = grant.organization_id
        author_id = record.principal.principal_id
        reviewer_id = uuid4()
        sandbox_id, profile_id, project_id = (uuid4() for _ in range(3))
        app_a, app_b = uuid4(), uuid4()
        manifest_a_pass, manifest_a_fail, manifest_b_pass = (uuid4() for _ in range(3))
        eval_a_pass, eval_a_fail, eval_b_pass = (uuid4() for _ in range(3))

        reviewer_subject = f"sim-reviewer-{reviewer_id}"
        reviewer_record = record.model_copy(update={
            "subject": reviewer_subject,
            "principal": record.principal.model_copy(update={
                "principal_id": reviewer_id, "display_name": "独立签核人",
            }),
            "grants": tuple(
                grant.model_copy(
                    update={"grant_id": uuid4(), "action": action, "resource_id": key},
                )
                for action, key in (
                    ("harness.read", COLLECTION),
                    ("harness.profile.publish", profile_id),
                    ("harness.profile.bind", app_a),
                    ("harness.profile.bind", app_b),
                    ("evaluation.read", eval_a_pass),
                    ("application.read", app_a),
                    ("application.read", app_b),
                )
            ),
            "policy_version": "2",
        })
        environment.store.put_identity(reviewer_record)
        author_grants = tuple(
            grant.model_copy(update={"grant_id": uuid4(), "action": action, "resource_id": key})
            for action, key in (
                ("harness.read", COLLECTION),
                ("harness.profile.write", profile_id),
                ("evaluation.read", eval_a_pass),
                ("evaluation.read", eval_a_fail),
                ("evaluation.read", eval_b_pass),
                ("application.read", app_a),
                ("application.read", app_b),
            )
        )
        environment.store.put_identity(record.model_copy(update={
            "grants": author_grants, "policy_version": str(int(record.policy_version) + 1),
        }))

        admin_url = make_url(os.environ["SENLY_TEST_DATABASE_URL"])
        admin = create_engine(admin_url, hide_parameters=True)
        restricted = create_engine(admin_url.set(username="senly_harness"), hide_parameters=True)
        service, _, _, original = scenario()
        scope = {"environment_id": record.environment_id, "organization_id": organization}
        context = actor(
            record.environment_id, organization, author_id, COLLECTION, "harness.read",
        ).model_copy(update={"purpose": grant.purpose})
        try:
            with scoped_transaction(admin, context) as conn:
                conn.execute(sandboxes.insert().values(
                    environment_id=context.environment_id, sandbox_profile_id=sandbox_id,
                    code="FR40-selector", runtime_kind="OSS07_GVISOR_PY312",
                    image_digest="4" * 64, cpu_millicores=500, memory_mib=1024,
                    network_policy="EGRESS_DENY", timeout_sec=30,
                ))
                conn.execute(profiles.insert().values(
                    **scope, profile_id=profile_id, code="inventory-ux",
                    name="库存选择器配置", revision="v1", status="Draft",
                    offline_gate_status="Pending", canary_pct=0, max_turns=6,
                    max_tool_calls=15, max_wall_sec=300, no_progress_limit=2,
                    context_token_budget=1000, sandbox_profile_id=sandbox_id,
                    created_by=author_id,
                ))
                conn.execute(text("""
                    INSERT INTO catalog.project (
                        environment_id, organization_id, project_id, version, created_at, created_by
                    ) VALUES (:environment_id,:organization_id,:project,1,now(),:principal)
                """), {**scope, "project": project_id, "principal": author_id})
                conn.execute(text("""
                    INSERT INTO catalog.project_revision (
                        environment_id, organization_id, project_id, revision, name, owner_id,
                        definition, recorded_at, recorded_by
                    ) VALUES (
                        :environment_id,:organization_id,:project,1,'库存项目',
                        :principal,'{}',now(),:principal
                    )
                """), {**scope, "project": project_id, "principal": author_id})
                for app_id, app_name in (
                    (app_a, "库存异常处置助手"), (app_b, "库存异常巡检助手"),
                ):
                    conn.execute(text("""
                        INSERT INTO catalog.application (
                            environment_id, organization_id, application_id, project_id,
                            version, created_at, created_by
                        ) VALUES (:environment_id,:organization_id,:app,:project,1,now(),:principal)
                    """), {**scope, "app": app_id, "project": project_id, "principal": author_id})
                    conn.execute(text("""
                        INSERT INTO catalog.application_revision (
                            environment_id, organization_id, application_id, revision, name,
                            owner_id, definition, recorded_at, recorded_by
                        ) VALUES (
                            :environment_id,:organization_id,:app,1,:name,
                            :principal,'{}',now(),:principal
                        )
                    """), {**scope, "app": app_id, "name": app_name, "principal": author_id})

            def seed_eval(
                eval_id: UUID, manifest_id: UUID, app_id: UUID, app_name: str,
                revision: int, verdict: Verdict, completed_at: datetime, req_key: str,
            ) -> None:
                run = service.create(
                    context.model_copy(update={
                        "resource_id": original.application_id,
                        "action": "application.run",
                    }),
                    original.model_copy(update={"purpose": context.purpose}),
                    req_key,
                )
                service.activate(
                    RunScope(record.environment_id, organization, run.run_id),
                    int(run.version), authorized=True,
                )
                with scoped_transaction(admin, context) as conn:
                    step_id, job_id = conn.execute(text(
                        "SELECT step_id, job_id FROM runtime.job WHERE run_id=:run_id",
                    ), {"run_id": run.run_id}).one()
                    if revision > 1:
                        conn.execute(text("""
                            INSERT INTO catalog.application_revision (
                                environment_id, organization_id, application_id, revision, name,
                                owner_id, definition, recorded_at, recorded_by
                            ) VALUES (
                                :environment_id,:organization_id,:app,:rev,:name,
                                :principal,'{}',now(),:principal
                            )
                        """), {
                            **scope, "app": app_id, "rev": revision,
                            "name": app_name, "principal": author_id,
                        })
                    conn.execute(text("""
                        INSERT INTO catalog.application_submission (
                            environment_id, organization_id, application_id, revision,
                            submitted_by, reason, configuration_checksum, dependency_versions,
                            evaluation_manifest_id
                        ) VALUES (
                            :environment_id,:organization_id,:app,:rev,:principal,'测试提交',
                            :digest,'[]',:manifest
                        )
                    """), {
                        **scope, "app": app_id, "rev": revision, "principal": author_id,
                        "digest": "a" * 64, "manifest": manifest_id,
                    })
                    snapshot_digest = "b" * 64
                    sample = GoldenTaskSample(
                        environment_id=record.environment_id, organization_id=organization,
                        sample_id=uuid4(), source_ref=uuid4(), license_ref=uuid4(),
                        source_version="1", input_ref=uuid4(), expected_evidence_ids=[],
                        expected_business_rule="遵守审批", actor_scope=author_id,
                        risk_class="LOW", annotator_id=author_id, reviewer_id=reviewer_id,
                        evaluation_version=uuid4(), required=True, source_run_id=None,
                    )
                    item_state = (
                        VerificationItemState.Passed if verdict == Verdict.Passed
                        else VerificationItemState.Failed
                    )
                    report = EvaluationExecutionReport(
                        evaluation_id=eval_id, rule_ref=uuid4(), executor_id=author_id,
                        delegation_id=uuid4(), delegation_approval_ref=uuid4(),
                        snapshot_sha256=snapshot_digest, rule_checksum="c" * 64,
                        completed_at=completed_at, verdict=verdict,
                        summary=VerificationSummary(
                            original_denominator="1", required_count="1",
                            passed_count="1" if verdict == Verdict.Passed else "0",
                            failed_count="0" if verdict == Verdict.Passed else "1",
                            not_run_count="0", pending_count="0", blocked_count="0",
                            not_applicable_count="0",
                            all_required_passed=verdict == Verdict.Passed,
                            evidence_complete=True,
                            passed_ratio=1.0 if verdict == Verdict.Passed else 0.0,
                        ),
                        samples=[EvaluationSampleResult(
                            environment_id=record.environment_id, organization_id=organization,
                            evaluation_id=eval_id, sample=sample, result_version="1",
                            state=item_state,
                            response_kind=EvaluationResponseKind.ANSWER,
                            evaluator_kind=EvaluatorKind.RULE,
                            score=1.0 if verdict == Verdict.Passed else 0.0,
                            actual_result_ref="res-1", reason_ref=None, evidence_refs=[],
                            call_ids=[], evaluated_at=completed_at, error=None,
                        )],
                    )
                    result_ref = uuid4()
                    conn.execute(text("""
                        INSERT INTO runtime.result (
                            environment_id, organization_id, run_id, result_ref, resource_type,
                            object_id, version, schema_id, schema_version, content
                        ) VALUES (
                            :environment_id,:organization_id,:run,:result_ref,'reference',
                            :eval_id,1,'urn:senly:lld:quality:1.0.0#/$defs/EvaluationExecutionReport',
                            '1.0.0','{}'
                        )
                    """), {
                        **scope, "run": run.run_id, "result_ref": result_ref, "eval_id": eval_id,
                    })
                    conn.execute(text("""
                        INSERT INTO quality.evaluation (
                            environment_id, organization_id, evaluation_id, manifest_id, run_id,
                            step_id, job_id, initiator_id, executor_id, purpose, request_key,
                            request_digest, snapshot, dependency_snapshot, fixed_samples
                        ) VALUES (
                            :environment_id,:organization_id,:eval_id,:manifest,:run,:step,:job,
                            :principal,:principal,:purpose,:req,:digest,
                            CAST(:snap AS jsonb), CAST(:deps AS jsonb), CAST(:samples AS jsonb)
                        )
                    """), {
                        **scope, "eval_id": eval_id, "manifest": manifest_id,
                        "run": run.run_id, "step": step_id, "job": job_id,
                        "principal": author_id, "purpose": context.purpose,
                        "req": req_key, "digest": "d" * 64,
                        "snap": json.dumps({
                            "original_denominator": "1", "snapshot_sha256": snapshot_digest,
                        }),
                        "deps": json.dumps({
                            "application_id": str(app_id), "revision": str(revision),
                        }),
                        "samples": json.dumps([sample.model_dump(mode="json")]),
                    })
                    conn.execute(text("""
                        INSERT INTO quality.evaluation_result (
                            environment_id, organization_id, evaluation_id, result_ref,
                            report, observations
                        ) VALUES (
                            :environment_id,:organization_id,:eval_id,:result_ref,
                            CAST(:report AS jsonb), '{}'::jsonb
                        )
                    """), {
                        **scope, "eval_id": eval_id, "result_ref": result_ref,
                        "report": json.dumps(report.model_dump(mode="json")),
                    })

            t0 = datetime.now(UTC)
            seed_eval(
                eval_a_fail, manifest_a_fail, app_a, "库存异常处置助手", 1, Verdict.Failed,
                t0 - timedelta(minutes=3), "ev-a-fail",
            )
            seed_eval(
                eval_a_pass, manifest_a_pass, app_a, "库存异常处置助手", 2, Verdict.Passed,
                t0 - timedelta(minutes=2), "ev-a-pass",
            )
            seed_eval(
                eval_b_pass, manifest_b_pass, app_b, "库存异常巡检助手", 1, Verdict.Passed,
                t0 - timedelta(minutes=1), "ev-b-pass",
            )

            app = create_application(
                environment.settings, environment.store, environment.http_client,
                environment.secret_provider,
            )
            identity_svc: IdentityService = app.state.identity_service

            def auth_multi(
                request: Request, resource: UUID, action: str,
            ) -> TrustedExecutionContext:
                authorization = request.headers.get("Authorization", "")
                scheme, _, token = authorization.partition(" ")
                credentials = (
                    HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
                    if scheme and token else None
                )
                return identity_svc.authorize(
                    identity_svc.authenticate(request, credentials),
                    AccessRequest(
                        environment_id=record.environment_id, organization_id=organization,
                        action=action, resource_id=resource,
                        purpose=grant.purpose, delegation_id=None,
                    ),
                )

            app.include_router(harness_routes(HarnessStore(restricted), auth_multi))
            author_headers = {"Authorization": "Bearer " + environment.token()}
            reviewer_headers = {
                "Authorization": "Bearer " + environment.token(sub=reviewer_subject),
            }

            with TestClient(app) as client:
                by_name = client.get(
                    f"{BASE}/offline-evaluations?q=库存异常", headers=author_headers,
                )
                assert by_name.status_code == 200, by_name.text
                listed = by_name.json()
                assert len(listed) == 3
                assert {item["application_name"] for item in listed} == {
                    "库存异常处置助手", "库存异常巡检助手",
                }
                by_id = client.get(
                    f"{BASE}/offline-evaluations?q={eval_a_pass}", headers=author_headers,
                )
                assert [item["evaluation_id"] for item in by_id.json()] == [str(eval_a_pass)]
                empty_search = client.get(
                    f"{BASE}/offline-evaluations?q=不存在的应用", headers=author_headers,
                )
                assert empty_search.json() == []

                # Revoke eval_b_pass permission -> excluded from search results
                environment.store.put_identity(record.model_copy(update={
                    "grants": tuple(g for g in author_grants if g.resource_id != eval_b_pass),
                    "policy_version": str(int(record.policy_version) + 2),
                }))
                after_revoke = client.get(
                    f"{BASE}/offline-evaluations?q=库存异常", headers=author_headers,
                ).json()
                assert all(item["evaluation_id"] != str(eval_b_pass) for item in after_revoke)

                # Unauthorized evaluation_id on validate is rejected with 403
                unauthorized_gate = client.post(
                    f"{BASE}/profiles/{profile_id}/validate",
                    headers={
                        **author_headers, "If-Match": '"1"', "Idempotency-Key": str(uuid4()),
                    },
                    json={"evaluation_id": str(eval_b_pass)},
                )
                assert unauthorized_gate.status_code == 403
                assert unauthorized_gate.json()["code"] == "EVALUATION_SCOPE_DENIED"
                unchanged = client.get(f"{BASE}/profiles", headers=author_headers).json()[0]
                assert unchanged["version"] == "1" and unchanged["offline_gate_status"] == "Pending"

                # Failed report keeps profile in Draft
                failed_gate = client.post(
                    f"{BASE}/profiles/{profile_id}/validate",
                    headers={
                        **author_headers, "If-Match": '"1"', "Idempotency-Key": str(uuid4()),
                    },
                    json={"evaluation_id": str(eval_a_fail)},
                )
                assert failed_gate.status_code == 200
                assert failed_gate.json()["status"] == "Draft"
                assert failed_gate.json()["offline_gate_status"] == "Failed"
                assert client.post(
                    f"{BASE}/profiles/{profile_id}/publish",
                    headers={
                        **reviewer_headers, "If-Match": '"2"', "Idempotency-Key": str(uuid4()),
                    },
                ).status_code == 422

                # Browser UX check for J09
                with socket.socket() as listener:
                    listener.bind(("127.0.0.1", 0))
                    listener.listen()
                    server = uvicorn.Server(
                        uvicorn.Config(app, access_log=False, log_level="error"),
                    )
                    thread = Thread(
                        target=server.run, kwargs={"sockets": [listener]}, daemon=True,
                    )
                    thread.start()
                    try:
                        api_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
                        subprocess.run(
                            ["node", str(Path(__file__).with_name("ux_browser.check.mjs"))],
                            cwd=Path(__file__).resolve().parents[3], check=True,
                            env={
                                **os.environ,
                                "SENLY_FR40_BROWSER_API": api_url,
                                "SENLY_FR40_BROWSER_PROFILE": str(profile_id),
                                "SENLY_FR40_BROWSER_ORG": str(organization),
                                "SENLY_FR40_BROWSER_AUTHOR": author_headers["Authorization"],
                                "SENLY_FR40_BROWSER_REVIEWER": reviewer_headers["Authorization"],
                                "SENLY_FR40_BROWSER_EVAL_PASS": str(eval_a_pass),
                                "SENLY_FR40_BROWSER_APP_A": str(app_a),
                                "SENLY_FR40_BROWSER_APP_B": str(app_b),
                            },
                            timeout=100,
                        )
                    finally:
                        server.should_exit = True
                        thread.join(timeout=10)

                # Mismatched App B bind still rejected by server, App A bound & verified
                mismatch = client.post(
                    f"{BASE}/profiles/{profile_id}/bind",
                    headers={
                        **reviewer_headers, "If-Match": '"5"', "Idempotency-Key": str(uuid4()),
                    },
                    json={"application_id": str(app_b), "canary": False},
                )
                assert mismatch.status_code == 422
                assert mismatch.json()["code"] == "PROFILE_EVALUATION_SCOPE_CHANGED"

                target_after = client.get(
                    f"{BASE}/profiles/{profile_id}/binding-target", headers=reviewer_headers,
                )
                assert target_after.status_code == 200
                assert target_after.json()["application_id"] == str(app_a)
                bound_id = target_after.json()["current_binding"]["active_profile_id"]
                assert bound_id == str(profile_id)
        finally:
            service.engine.dispose()
            admin.dispose()
            restricted.dispose()

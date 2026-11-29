from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.assets.errors import AssetFailure
from senly.assets.revisions import AssetService
from senly.contracts.asset_models import AssetPackageFile
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.service import IdentityService
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from starlette.testclient import TestClient
from test_asset_revisions import grant_permissions, publish_revision

from tests.acceptance.asset_support import context_definition, skill_definition
from tests.security.test_request_identity import IdentityEnvironment


@pytest.fixture
def skill_gateway_engine(asset_engine: Engine) -> Iterator[Engine]:
    from sqlalchemy import create_engine

    engine = create_engine(
        asset_engine.url.set(username="senly_fr07_gateway"), hide_parameters=True,
    )
    yield engine
    engine.dispose()


def test_agent_uses_only_published_skill_revision_and_current_authority(
    environment: IdentityEnvironment, asset_client: TestClient, skill_gateway_engine: Engine,
) -> None:
    from senly.agent.context_builder import ContextBuilder
    from senly.agent.skill_bindings import SkillAssetVersion, SkillBinding, SkillPermission
    from senly.agent.skills import SkillResolver, skill_files_checksum
    from senly.agent.tool_registry import AgentRole, ToolRegistry
    from senly.contracts.catalog import ToolCatalog
    from senly.contracts.models import Authority, BusinessState, CreateRunRequest
    from senly.model_gateway.bindings import ModelSelection
    from senly.model_gateway.tokenizer import TextCapacityLimits
    from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
    from senly.runtime.results import ResultStore, RunScope
    from senly.runtime.service import RunService
    from senly.runtime.stream import StreamStore
    from sqlalchemy import create_engine

    organization = environment.identity.memberships[0].organization_id
    employee = environment.identity.principal.principal_id
    role_id = uuid4()
    budget_scope_id = uuid4()
    record = environment.identity
    environment.identity = record.model_copy(update={
        "policy_version": str(int(record.policy_version) + 1),
        "memberships": (
            record.memberships[0].model_copy(update={"role_ids": [role_id]}),
        ),
    })
    environment.store.put_identity(environment.identity)
    grant_permissions(environment, organization, ("skill.create", "context_profile.create"))
    headers = {"Authorization": "Bearer " + environment.token()}

    def post(path: str, body: dict[str, Any]):
        return asset_client.post(
            path, json=body, headers={**headers, "Idempotency-Key": str(uuid4())},
        )

    profile_response = post("/api/v1/context-profiles", {
        "name": "SIMULATED执行上下文", "owner_id": str(employee), "revision": "1",
        "definition": {
            **context_definition(), "purpose": "SIMULATED-FR31",
            "allowed_roles": [str(role_id)], "budget_scope_id": str(budget_scope_id),
        },
        "import_ref": None,
    })
    assert profile_response.status_code == 201, profile_response.text
    profile = profile_response.json()
    profile_id = UUID(profile["profile_id"])
    release_actions = (
        "asset_revision.read", "asset_revision.validate", "asset_revision.submit",
        "asset_revision.review", "asset_revision.publish", "asset_revision.disable",
    )
    grant_permissions(environment, UUID(profile["asset_revision_id"]), release_actions)
    grant_permissions(environment, profile_id, ("asset_revision.read", "context_profile.read"))
    publish_revision(asset_client, headers, profile)
    skill_response = post("/api/v1/skills", {
        "name": "SIMULATED资料引用核查", "owner_id": str(employee), "revision": "1",
        "definition": {
            **skill_definition(profile_id), "purpose": "SIMULATED-FR31",
            "allowed_roles": [str(role_id)], "required_permissions": ["context_profile.read"],
            "budget_scope_id": str(budget_scope_id),
        },
        "import_ref": None,
    })
    assert skill_response.status_code == 201, skill_response.text
    skill = skill_response.json()
    skill_id = UUID(skill["skill_id"])
    skill_path = f"/api/v1/skills/{skill_id}"
    grant_permissions(environment, skill_id, ("skill.read", "skill.update"))
    grant_permissions(environment, UUID(skill["asset_revision_id"]), release_actions)
    saved = post(skill_path + "/package", {"content": "引用核查需要原文件。", "result": None})
    assert saved.status_code == 200, saved.text
    previous_skill_id = skill_id
    imported = post("/api/v1/skills/import", saved.json())
    assert imported.status_code == 201, imported.text
    skill = imported.json()
    skill_id = UUID(skill["skill_id"])
    assert skill_id != previous_skill_id
    skill_path = f"/api/v1/skills/{skill_id}"
    grant_permissions(environment, skill_id, ("skill.read", "skill.update"))
    grant_permissions(environment, UUID(skill["asset_revision_id"]), release_actions)
    imported_package = asset_client.get(skill_path + "/package", headers=headers)
    assert imported_package.status_code == 200, imported_package.text
    files = [AssetPackageFile.model_validate(item) for item in imported_package.json()["files"]]
    assert {file.resource_id for file in files} == {skill_id}
    publish_revision(
        asset_client, headers, skill, [{"resource_id": str(profile_id), "version": "1"}],
    )
    pin = SkillBinding(
        skill=SkillAssetVersion(
            asset_id=skill_id, revision_id=UUID(skill["asset_revision_id"]), revision="1",
            checksum=skill["checksum"],
        ),
        context_profile=SkillAssetVersion(
            asset_id=profile_id, revision_id=UUID(profile["asset_revision_id"]), revision="1",
            checksum=profile["checksum"],
        ),
        files_checksum=skill_files_checksum(files),
        permissions=(SkillPermission(resource_id=profile_id, action="context_profile.read"),),
    )
    state = cast(FastAPI, asset_client.app).state
    identity = cast(IdentityService, state.identity_service)
    assets = cast(AssetService, state.asset_service)
    tool_catalog = Path(__file__).parents[3] / "design/lld/tool-catalog.json"
    tools = ToolRegistry(ToolCatalog.model_validate_json(tool_catalog.read_bytes()), assets.schemas)
    node = NodeDefinition(
        "verify-references", agent_skills=(pin,), agent_tools=tools.bind(AgentRole.PLAN, ()),
    )
    authenticated = identity.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
    )

    def current_roles(
        _connection: Connection, context: TrustedExecutionContext,
    ) -> frozenset[str]:
        current = identity.read_current(authenticated)
        assert current.principal.principal_id == context.executor_id
        return frozenset(
            str(item) for membership in current.memberships
            if (membership.environment_id, membership.organization_id)
            == (context.environment_id, context.organization_id)
            and membership.valid_from <= datetime.now(UTC)
            and (membership.valid_until is None or datetime.now(UTC) < membership.valid_until)
            for item in membership.role_ids or ()
        )

    def access(resource: UUID = skill_id, action: str = "skill.read") -> TrustedExecutionContext:
        return identity.authorize(authenticated, AccessRequest(
            environment_id=environment.settings.environment_id, organization_id=organization,
            resource_id=resource, action=action, purpose="SIMULATED-FR31",
        ))

    application_id, manifest_id = uuid4(), uuid4()
    admission = Admission(
        application_id, manifest_id, "urn:senly:lld:native:1.0.0#/$defs/EmptyParameters",
        "SIMULATED-skill-check", (node,),
        BusinessState(
            authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
            evidence_refs=[], not_applicable_reason="SIMULATED仅验证执行资料",
        ),
    )
    grant_permissions(environment, application_id, ("application.run",))
    runtime = create_engine(
        assets.engine.url.set(username="senly_c03_runtime"), hide_parameters=True,
    )
    try:
        runtime_schemas = assets.schemas.for_resource("urn:senly:lld:shared:1.0.0")
        results = ResultStore(runtime_schemas, {
            "urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0",
        })
        worker = RunService(
            StreamStore(runtime, results, timedelta(minutes=15)),
            SimulatedManifestProvider({manifest_id: admission}),
            mode="SIMULATED",
        )
        request = CreateRunRequest.model_validate({
            "application_id": str(application_id), "manifest_id": str(manifest_id),
            "input": {"text": "核查模拟资料引用", "resource_ids": [], "variables": {}},
            "purpose": "SIMULATED-FR31",
            "deadline_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
        })
        run = worker.create(access(application_id, "application.run"), request, str(uuid4()))
        task_scope = RunScope(environment.settings.environment_id, organization, run.run_id)
        worker.activate(task_scope, int(run.version), authorized=True)
        lease = worker.claim_step(task_scope, "runtime-compute", uuid4(), 120)
        assert lease is not None
        grant_permissions(environment, run.run_id, ("run.read",))
        checkpoint = worker.read_checkpoint(
            access(run.run_id, "run.read"), run.run_id, lease.step_id,
        )
        release_node = next(
            item for item in checkpoint["admission"]["nodes"]
            if item["node_key"] == checkpoint["step"]["node_key"]
        )
        bindings = tuple(SkillBinding.model_validate(item) for item in release_node["agent_skills"])
        assert bindings == node.agent_skills
    finally:
        runtime.dispose()

    resolver = SkillResolver(assets, current_roles)
    builder = ContextBuilder(tools, results, assets.authorize, skills=resolver)
    capacity = TextCapacityLimits(input_tokens=40000, output_tokens=5000, context_tokens=45000)
    selection = ModelSelection(
        manifest_id=manifest_id, node_key=node.node_key, capability="text",
        model_id=uuid4(), revision="1",
    )
    with skill_gateway_engine.begin() as connection:
        privileges = connection.execute(text("""
            SELECT has_table_privilege(current_user, 'assets.decision', 'SELECT'),
                has_function_privilege('senly_c03_runtime',
                    'assets.read_published_skill_package(uuid,uuid,uuid,text)', 'EXECUTE')
        """)).one()
        assert tuple(privileges) == (False, False)
        original_input = builder.build(
            connection, access(run.run_id, "run.read"), lease, selection, capacity,
            budget_scope_id, skill_id,
        )
        assert original_input.capacity == TextCapacityLimits(
            input_tokens=32000, output_tokens=4000, context_tokens=32000,
        )
        evidence = original_input.payload["evidence"]
        assert isinstance(evidence, list)
        (entry,) = evidence
        assert isinstance(entry, dict)
        assert entry["asset_revision_id"] == str(pin.skill.revision_id)
        assert entry["file_path"] == "SKILL.md"
        assert entry["content"] == next(file.content for file in files if file.path == "SKILL.md")
        assert connection.scalar(text("""
            SELECT assets.read_published_skill_package(:environment, :organization, :revision, NULL)
        """), {
            "environment": environment.settings.environment_id, "organization": uuid4(),
            "revision": pin.skill.revision_id,
        }) is None

    with assets.engine.begin() as connection:
        resolved = resolver.load(connection, access(), bindings, skill_id)
        assert resolved.instruction.path == "SKILL.md"
        assert "SIMULATED资料引用核查" in resolved.instruction.content
        assert resolved.context_profile.max_context_tokens == 32000
        assert resolver.read_file(
            connection, access(), node.agent_skills, skill_id, "templates/result.md",
        ).content == "引用核查需要原文件。"
        with pytest.raises(PermissionError, match="发布清单"):
            resolver.load(connection, access(), (), skill_id)
        with pytest.raises(PermissionError, match="权限目标"):
            missing_grant = pin.model_copy(update={"permissions": ()})
            resolver.load(connection, access(), (missing_grant,), skill_id)
    edited = post(skill_path + "/package", {"content": "草稿文件的核查说明。", "result": None})
    assert edited.status_code == 200 and edited.json()["version"] == "2", edited.text
    draft = asset_client.get(skill_path, headers=headers)
    assert draft.status_code == 200 and draft.json()["status"] == "Draft", draft.text
    assert draft.json()["revision"] == "2"
    renamed = asset_client.patch(
        skill_path, json={"name": "SIMULATED资料核查新修订"},
        headers={**headers, "Idempotency-Key": str(uuid4())},
    )
    assert renamed.status_code == 200 and renamed.json()["revision"] == "3", renamed.text
    latest = asset_client.get(skill_path + "/package", headers=headers)
    assert latest.status_code == 200, latest.text
    assert {file["resource_version"] for file in latest.json()["files"]} == {"3"}
    with assets.engine.begin() as connection:
        assert resolver.load(connection, access(), bindings, skill_id) == resolved
        assert resolver.read_file(
            connection, access(), node.agent_skills, skill_id, "templates/result.md",
        ).content == "引用核查需要原文件。"
    with skill_gateway_engine.begin() as connection:
        assert builder.build(
            connection, access(run.run_id, "run.read"), lease, selection, capacity,
            budget_scope_id, skill_id,
        ) == original_input
    original_roles = environment.identity.memberships
    record = environment.identity
    environment.identity = record.model_copy(update={
        "policy_version": str(int(record.policy_version) + 1),
        "memberships": tuple(item.model_copy(update={"role_ids": []}) for item in original_roles),
    })
    environment.store.put_identity(environment.identity)
    with pytest.raises(PermissionError, match="岗位"), assets.engine.begin() as connection:
        resolver.load(connection, access(), bindings, skill_id)
    with pytest.raises(PermissionError, match="岗位"), skill_gateway_engine.begin() as connection:
        builder.build(
            connection, access(run.run_id, "run.read"), lease, selection, capacity,
            budget_scope_id, skill_id,
        )
    record = environment.identity
    environment.identity = record.model_copy(update={
        "policy_version": str(int(record.policy_version) + 1),
        "memberships": original_roles,
    })
    environment.store.put_identity(environment.identity)
    disabled = asset_client.post(
        f"/api/v1/asset-revisions/{skill['asset_revision_id']}/disable",
        json={
            "revision": "1", "reason": "SIMULATED停用原发布",
            "effective_at": datetime.now(UTC).isoformat(), "open_work_snapshot_ref": str(uuid4()),
            "handoff_ref": None,
        },
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"5"'},
    )
    assert disabled.status_code == 200, disabled.text
    with pytest.raises(AssetFailure, match="状态"), assets.engine.begin() as connection:
        resolver.load(connection, access(), bindings, skill_id)
    with pytest.raises(AssetFailure, match="状态"), skill_gateway_engine.begin() as connection:
        builder.build(
            connection, access(run.run_id, "run.read"), lease, selection, capacity,
            budget_scope_id, skill_id,
        )


def test_skill_context_registration_detail_and_separate_read(
    environment: IdentityEnvironment, asset_client: TestClient
) -> None:
    organization = environment.identity.memberships[0].organization_id
    grant_permissions(
        environment,
        organization,
        ("skill.create", "skill.read", "context_profile.create", "context_profile.read"),
    )
    headers = {"Authorization": "Bearer " + environment.token()}
    context_body = {
        "name": "SIMULATED代码变更上下文",
        "owner_id": str(environment.identity.principal.principal_id),
        "revision": "1",
        "definition": context_definition(),
        "import_ref": None,
    }
    created_context = asset_client.post(
        "/api/v1/context-profiles",
        json=context_body,
        headers={**headers, "Idempotency-Key": "SIMULATED-FR31-context-create"},
    )
    assert created_context.status_code == 201
    profile = created_context.json()
    assert profile["name"] == context_body["name"]
    grant_permissions(
        environment,
        UUID(profile["profile_id"]),
        ("context_profile.read", "context_profile.update"),
    )
    read_context = asset_client.get(
        f"/api/v1/context-profiles/{profile['profile_id']}", headers=headers
    )
    assert read_context.status_code == 200
    assert read_context.json()["definition"]["max_context_tokens"] == 32000
    updated_definition = context_definition()
    updated_definition["max_context_tokens"] = 16000
    updated_context = asset_client.patch(
        f"/api/v1/context-profiles/{profile['profile_id']}",
        json={"name": profile["name"], "definition": updated_definition},
        headers={**headers, "Idempotency-Key": "SIMULATED-FR31-context-update"},
    )
    assert updated_context.status_code == 200
    assert updated_context.json()["revision"] == "2"
    reread = asset_client.get(
        f"/api/v1/context-profiles/{profile['profile_id']}", headers=headers
    )
    assert reread.status_code == 200
    assert reread.json()["definition"]["max_context_tokens"] == 16000
    profile_versions = asset_client.get(
        f"/api/v1/context-profiles/{profile['profile_id']}/versions", headers=headers
    )
    assert profile_versions.status_code == 200
    assert {item["revision"] for item in profile_versions.json()["items"]} == {"1", "2"}

    skill_body = {
        "name": "SIMULATED代码变更与合并检查",
        "owner_id": str(environment.identity.principal.principal_id),
        "revision": "1",
        "definition": skill_definition(UUID(profile["profile_id"])),
        "import_ref": None,
    }
    created = asset_client.post(
        "/api/v1/skills",
        json=skill_body,
        headers={**headers, "Idempotency-Key": "SIMULATED-FR31-skill-create"},
    )
    assert created.status_code == 201
    skill = created.json()
    assert skill["name"] == skill_body["name"]
    assert skill["status"] == "Draft"
    grant_permissions(
        environment,
        UUID(skill["skill_id"]),
        ("skill.read", "skill.update", "skill.validate", "skill.export"),
    )
    detail = asset_client.get(f"/api/v1/skills/{skill['skill_id']}", headers=headers)
    assert detail.status_code == 200 and detail.json()["checksum"] == skill["checksum"]
    skill_versions = asset_client.get(f"/api/v1/skills/{skill['skill_id']}/versions", headers=headers)
    assert skill_versions.status_code == 200
    assert [item["asset_revision_id"] for item in skill_versions.json()["items"]] == [skill["asset_revision_id"]]
    listing = asset_client.get("/api/v1/skills", headers=headers)
    assert listing.status_code == 200
    assert any(item["skill_id"] == skill["skill_id"] for item in listing.json()["items"])
    checked = asset_client.post(
        f"/api/v1/skills/{skill['skill_id']}/validate",
        json={"revision": "1", "dependency_versions": []},
        headers={
            **headers,
            "Idempotency-Key": "SIMULATED-FR31-skill-validate",
            "If-Match": '"1"',
        },
    )
    assert checked.status_code == 403
    grant_permissions(
        environment,
        UUID(skill["asset_revision_id"]),
        ("asset_revision.validate",),
    )
    checked = asset_client.post(
        f"/api/v1/skills/{skill['skill_id']}/validate",
        json={"revision": "1", "dependency_versions": []},
        headers={
            **headers,
            "Idempotency-Key": "SIMULATED-FR31-skill-validate",
            "If-Match": '"1"',
        },
    )
    assert checked.status_code == 200 and checked.json()["passed"] is True
    dependency_check = asset_client.post(
        f"/api/v1/skills/{skill['skill_id']}/dependencies/check",
        headers={
            **headers,
            "Idempotency-Key": "SIMULATED-FR31-skill-dependencies",
            "If-Match": '"2"',
        },
    )
    assert dependency_check.status_code == 200
    assert dependency_check.json()["passed"] is True
    exported = asset_client.post(
        f"/api/v1/skills/{skill['skill_id']}/export",
        json={"revision": "1", "format": "SKILL_MD", "purpose": "SIMULATED-FR31"},
        headers=headers,
    )
    assert exported.status_code == 200
    assert "# SIMULATED代码变更与合并检查" in exported.text


def test_artifact_registration_validation_review_delivery_and_receipt(
    environment: IdentityEnvironment, asset_client: TestClient
) -> None:
    import os

    from sqlalchemy import create_engine, text

    organization = environment.identity.memberships[0].organization_id
    object_id = uuid4()
    run_id = uuid4()
    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    with admin.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO runtime.run(environment_id,organization_id,run_id,initiator_id,"
                "executor_id,application_id,manifest_id,client_key,request_hash,status,version,"
                "deadline_at) VALUES "
                "(:environment,:organization,:run,:principal,:principal,:application,:manifest,"
                ":key,:digest,'Created',1,now()+interval '1 hour')"
            ),
            {
                "environment": environment.settings.environment_id,
                "organization": organization,
                "run": run_id,
                "principal": environment.identity.principal.principal_id,
                "application": uuid4(),
                "manifest": uuid4(),
                "key": f"SIMULATED-FR31-{run_id}",
                "digest": "b" * 64,
            },
        )
        connection.execute(
            text(
                "INSERT INTO content.object_content(environment_id,organization_id,object_id,"
                "object_key,media_type,size_bytes,checksum,created_at) VALUES "
                "(:environment,:organization,:object,:key,'text/markdown',16,:checksum,now())"
            ),
            {
                "environment": environment.settings.environment_id,
                "organization": organization,
                "object": object_id,
                "key": f"SIMULATED-FR31/{object_id}",
                "checksum": "a" * 64,
            },
        )
    admin.dispose()
    grant_permissions(
        environment,
        organization,
        ("artifact.create", "artifact.read"),
    )
    headers = {"Authorization": "Bearer " + environment.token()}
    body: dict[str, Any] = {
        "artifact_id": None,
        "artifact_version": "1",
        "object_ref": str(object_id),
        "source_run_id": str(run_id),
        "template_ref": None,
        "source_refs": [],
        "purpose": "SIMULATED-FR31成果",
        "retention_policy_id": str(uuid4()),
        "license_ref": str(uuid4()),
    }
    created = asset_client.post(
        "/api/v1/artifacts",
        json=body,
        headers={**headers, "Idempotency-Key": "SIMULATED-FR31-artifact-create"},
    )
    assert created.status_code == 201
    artifact = created.json()
    assert artifact["status"] == "Draft"
    grant_permissions(
        environment,
        UUID(artifact["artifact_id"]),
        (
            "artifact.read",
            "artifact.validate",
            "artifact.review",
            "artifact.publish",
            "artifact.deliver",
        ),
    )
    checked = asset_client.post(
        f"/api/v1/artifacts/{artifact['artifact_id']}/validate",
        json={"revision": "1", "dependency_versions": []},
        headers={
            **headers,
            "Idempotency-Key": "SIMULATED-FR31-artifact-validate",
            "If-Match": '"1"',
        },
    )
    assert checked.status_code == 200 and checked.json()["passed"] is True
    evaluation = checked.json()["validation_id"]
    reviewed = asset_client.post(
        f"/api/v1/artifacts/{artifact['artifact_id']}/review",
        json={
            "revision": "1",
            "reason": "SIMULATED成果复核",
            "evaluation_ref": evaluation,
            "decision": "APPROVE",
            "evidence_refs": ["SIMULATED复核记录"],
        },
        headers={
            **headers,
            "Idempotency-Key": "SIMULATED-FR31-artifact-review",
            "If-Match": '"2"',
        },
    )
    assert reviewed.status_code == 200 and reviewed.json()["review_state"] == "Approved"
    review_ref = reviewed.json()["review_ref"]
    published = asset_client.post(
        f"/api/v1/artifacts/{artifact['artifact_id']}/publish",
        json={
            "revision": "1",
            "review_ref": review_ref,
            "evaluation_ref": evaluation,
            "dependency_versions": [],
            "reason": "SIMULATED成果发布",
        },
        headers={
            **headers,
            "Idempotency-Key": "SIMULATED-FR31-artifact-publish",
            "If-Match": '"3"',
        },
    )
    assert published.status_code == 200 and published.json()["status"] == "Published"
    receiver = environment.identity.principal.principal_id
    delivered = asset_client.post(
        f"/api/v1/artifacts/{artifact['artifact_id']}/deliver",
        json={
            "revision": "1",
            "artifact_id": artifact["artifact_id"],
            "version": "1",
            "run_id": str(uuid4()),
            "receiver_id": str(receiver),
            "purpose": "SIMULATED-FR31",
        },
        headers={**headers, "Idempotency-Key": "SIMULATED-FR31-artifact-deliver"},
    )
    assert delivered.status_code == 202, delivered.text
    delivery = delivered.json()
    assert delivery["status"] == "Delivered" and delivery["artifact_id"] == artifact["artifact_id"]
    grant_permissions(environment, UUID(delivery["delivery_id"]), ("asset_delivery.receive",))
    received = asset_client.post(
        f"/api/v1/asset-deliveries/{delivery['delivery_id']}/receive",
        json={
            "delivery_id": delivery["delivery_id"],
            "revision": "1",
            "receiver_id": str(receiver),
            "decision": "ACCEPT",
            "reason": "SIMULATED成果已读取",
            "evidence_refs": ["SIMULATED接收记录"],
        },
        headers={**headers, "Idempotency-Key": "SIMULATED-FR31-artifact-receive"},
    )
    assert received.status_code == 200, received.text
    assert received.json()["status"] == "Received"

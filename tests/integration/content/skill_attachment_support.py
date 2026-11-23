import json
from contextlib import ExitStack
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from typing import TYPE_CHECKING, cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import SecretStr
from senly.agent.context_builder import ContextBuilder
from senly.agent.skill_bindings import SkillAssetVersion, SkillBinding, SkillPermission
from senly.agent.skills import SkillResolver, skill_files_checksum
from senly.agent.tool_registry import AgentRole, ToolRegistry
from senly.assets.api import install_assets
from senly.assets.revisions import AssetService
from senly.content.errors import ContentFailure
from senly.content.run_originals import RunOriginalPolicy, RunOriginals
from senly.contracts.asset_models import AssetPackageFile, ContextProfileDefinition
from senly.contracts.catalog import ToolCatalog
from senly.contracts.models import Authority, BusinessState, CreateRunRequest
from senly.contracts.registry import SchemaRegistry
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AccessRequest, ResourceGrant, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.model_gateway.bindings import ModelSelection
from senly.model_gateway.tokenizer import TextCapacityLimits
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.api import install_runtime
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from tests.acceptance.asset_support import publish_revision, skill_definition
from tests.security.test_request_identity import IdentityEnvironment

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


def assert_published_skill_attachment(
    environment: IdentityEnvironment, owner: Engine,
    profile: ContextProfileDefinition, file: AssetPackageFile, source_id: UUID,
    storage: "S3Client", bucket: str,
) -> None:
    organization = environment.identity.memberships[0].organization_id
    employee = environment.identity.principal.principal_id
    environment_id = environment.settings.environment_id
    role = uuid4()
    record = environment.identity
    environment.identity = record.model_copy(update={
        "memberships": (record.memberships[0].model_copy(update={"role_ids": [role]}),),
        "policy_version": str(int(record.policy_version) + 1),
    })
    assert isinstance(environment.store, PostgresIdentityStore)
    store = environment.store
    store.put_identity(environment.identity)

    def grant(resource: UUID, *actions: str) -> None:
        now = datetime.now(UTC)
        current = environment.identity
        permissions = tuple(ResourceGrant(
            environment_id=environment_id, organization_id=organization, resource_id=resource,
            action=action, purpose=profile.purpose, grant_id=uuid4(),
            valid_from=now - timedelta(seconds=1), valid_until=now + timedelta(minutes=5),
            revoked_at=None, approval_ref=uuid4(),
        ) for action in actions)
        environment.identity = current.model_copy(update={
            "grants": (*current.grants, *permissions),
            "policy_version": str(int(current.policy_version) + 1),
        })
        store.put_identity(environment.identity)

    grant(organization, "skill.create", "context_profile.create")
    schema_root = Path(__file__).parents[3] / "design/lld"
    documents = [json.loads(path.read_text()) for path in schema_root.glob("*.schema.json")
                 if path.name != "sample.schema.json"]
    schemas = SchemaRegistry(documents[0], documents[1:])
    asset_engine = create_engine(owner.url.set(username="senly_fr31_assets"), hide_parameters=True)
    gateway = create_engine(owner.url.set(username="senly_fr07_gateway"), hide_parameters=True)
    runtime = create_engine(owner.url.set(username="senly_c03_runtime"), hide_parameters=True)
    try:
        with ExitStack() as lifetime:
            client = environment.client()
            app = cast(FastAPI, client.app)
            identity = cast(IdentityService, app.state.identity_service)
            headers = {"Authorization": "Bearer " + environment.token()}
            auth_request = Request({
                "type": "http", "headers": [(b"authorization", headers["Authorization"].encode())],
            })

            def authorize(
                request: Request, resource: UUID, action: str,
            ) -> TrustedExecutionContext:
                scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
                current = identity.authenticate(request, HTTPAuthorizationCredentials(
                    scheme=scheme, credentials=token,
                ))
                return identity.authorize(current, AccessRequest(
                    environment_id=environment_id, organization_id=organization,
                    resource_id=resource, action=action, purpose=profile.purpose,
                ))

            def read_current(
                request: Request, connection: Connection, context: TrustedExecutionContext,
                resource: UUID, action: str,
            ) -> TrustedExecutionContext:
                current = authorize(request, resource, action)
                require_current_authorization(
                    connection, store, identity, current, resource, action, restricted_locks=True,
                    authenticated_identity=request.state.senly_authenticated_identity,
                )
                return current

            assets = AssetService(
                asset_engine, schemas,
                lambda connection, context, resource, action: read_current(
                    auth_request, connection, context, resource, action,
                ),
            )
            install_assets(
                app, assets, authorize,
                lambda request, action: authorize(request, organization, action),
                CursorCodec(SecretStr(token_urlsafe(48)), 3600),
                authorize_in_transaction=read_current,
            )
            originals = RunOriginals(storage, bucket, assets.authorize)
            provider = SimulatedManifestProvider({})
            results = ResultStore(schemas.for_resource("urn:senly:lld:shared:1.0.0"), {
                "urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0",
            })
            runs = RunService(
                StreamStore(runtime, results, timedelta(minutes=5)), provider,
                mode="SIMULATED", originals=originals,
            )
            install_runtime(
                app, runs, authorize, CursorCodec(SecretStr(token_urlsafe(48)), 3600),
                lambda request: (None, []),
            )
            lifetime.enter_context(client)
            release = ("asset_revision.read", "asset_revision.validate", "asset_revision.submit",
                       "asset_revision.review", "asset_revision.publish")

            profile_body = profile.model_dump(mode="json")
            profile_body["allowed_roles"] = [str(role)]
            properties = {"revision": "1", "import_ref": None, "owner_id": str(employee)}
            created_profile = client.post("/api/v1/context-profiles", json={
                **properties, "name": "SIMULATED配套文件上下文", "definition": profile_body,
            }, headers={**headers, "Idempotency-Key": str(uuid4())})
            assert created_profile.status_code == 201, created_profile.text
            profile_data = created_profile.json()
            profile_id = UUID(profile_data["profile_id"])
            grant(UUID(profile_data["asset_revision_id"]), *release)
            grant(
                profile_id, "asset_revision.read", "context_profile.read", "context_profile.update",
            )
            publish_revision(client, headers, profile_data)
            created_skill = client.post("/api/v1/skills", json={
                **properties, "name": "SIMULATED引用原件", "definition": {
                    **skill_definition(profile_id), "allowed_roles": [str(role)],
                    "purpose": profile.purpose, "budget_scope_id": str(profile.budget_scope_id),
                    "required_permissions": ["context_profile.read"],
                    "supporting_files": [str(file.resource_id)],
                },
            }, headers={**headers, "Idempotency-Key": str(uuid4())})
            assert created_skill.status_code == 201, created_skill.text
            original_id = UUID(created_skill.json()["skill_id"])
            grant(original_id, "skill.read")
            original = client.get(f"/api/v1/skills/{original_id}/package", headers=headers)
            assert original.status_code == 200, original.text
            package = original.json()
            package["files"].append(file.model_dump(mode="json"))
            imported = client.post("/api/v1/skills/import", json=package,
                                   headers={**headers, "Idempotency-Key": str(uuid4())})
            assert imported.status_code == 201, imported.text
            skill = imported.json()
            skill_id = UUID(skill["skill_id"])
            revision_id = UUID(skill["asset_revision_id"])
            grant(skill_id, "skill.read", "skill.export")
            grant(revision_id, *release)
            publish_revision(
                client, headers, skill, [{"resource_id": str(profile_id), "version": "1"}],
            )
            path = f"/api/v1/skills/{skill_id}/package"
            package_read = client.get(path, headers=headers)
            assert package_read.status_code == 200, package_read.text
            files = [AssetPackageFile.model_validate(item) for item in package_read.json()["files"]]
            assert file in files
            pin = SkillBinding(
                skill=SkillAssetVersion(asset_id=skill_id, revision_id=revision_id, revision="1",
                                        checksum=skill["checksum"]),
                context_profile=SkillAssetVersion(
                    asset_id=profile_id, revision_id=UUID(profile_data["asset_revision_id"]),
                    revision="1", checksum=profile_data["checksum"],
                ),
                files_checksum=skill_files_checksum(files),
                permissions=(
                    SkillPermission(resource_id=profile_id, action="context_profile.read"),
                ),
            )

            def roles(_connection: Connection, context: TrustedExecutionContext) -> frozenset[str]:
                current = identity.read_current(auth_request.state.senly_authenticated_identity)
                return frozenset(str(item) for membership in current.memberships
                                 if membership.organization_id == context.organization_id
                                 for item in membership.role_ids or ())

            resolver = SkillResolver(assets, roles)
            draft = client.patch(f"/api/v1/context-profiles/{profile_id}", json={
                "definition": {**profile_body, "source_use_policy_ref": str(uuid4())},
            }, headers={**headers, "Idempotency-Key": str(uuid4())})
            assert draft.status_code == 200 and draft.json()["revision"] == "2", draft.text
            assert client.get(path, headers=headers).json()["context_profile"]["version"] == "1"
            tools = ToolRegistry(
                ToolCatalog.model_validate_json((schema_root / "tool-catalog.json").read_bytes()),
                schemas,
            )
            application_id, manifest_id = uuid4(), uuid4()
            node_key = "skill-attachment"
            admission = Admission(
                application_id, manifest_id,
                "urn:senly:lld:native:1.0.0#/$defs/EmptyParameters", "SIMULATED-配套资料核查",
                (NodeDefinition(node_key, agent_tools=tools.bind(AgentRole.PLAN, ()),
                                agent_skills=(pin,)),),
                BusinessState(
                    authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
                    evidence_refs=[], not_applicable_reason="SIMULATED核查原件无需源交易",
                ),
                original_policy=RunOriginalPolicy(
                    source_policy_id=profile.source_use_policy_ref,
                    retention_policy_id=profile.retention_policy_id,
                    max_total_bytes=int(file.byte_length),
                ),
            )
            provider.admissions[manifest_id] = admission
            grant(application_id, "application.run")
            run_request = CreateRunRequest.model_validate({
                "application_id": application_id, "manifest_id": manifest_id,
                "input": {"text": "SIMULATED核查原件", "resource_ids": [], "variables": {}},
                "purpose": profile.purpose, "deadline_at": datetime.now(UTC) + timedelta(minutes=5),
            })
            attachment_request = CreateRunRequest.model_validate({
                **run_request.model_dump(mode="json", exclude_none=True),
                "input": {"text": "SIMULATED直接提交原件", "resource_ids": [file.resource_id],
                          "variables": {}},
            })
            attachment_headers = {**headers, "Idempotency-Key": str(uuid4())}
            attachment_body = attachment_request.model_dump(mode="json", exclude_none=True)
            submitted = client.post(
                "/api/v1/runs", json=attachment_body, headers=attachment_headers,
            )
            assert submitted.status_code == 202, submitted.text
            duplicate = client.post(
                "/api/v1/runs", json=attachment_body, headers=attachment_headers,
            )
            assert duplicate.status_code == 202, duplicate.text
            assert duplicate.json()["run_id"] == submitted.json()["run_id"]
            duplicate_file = client.post("/api/v1/runs", json={
                **attachment_body, "input": {
                    **attachment_body["input"], "resource_ids": [str(file.resource_id)] * 2,
                },
            }, headers={**headers, "Idempotency-Key": str(uuid4())})
            assert duplicate_file.status_code == 422, duplicate_file.text
            attachment_id = UUID(submitted.json()["run_id"])
            attachment_scope = RunScope(environment_id, organization, attachment_id)
            attachment_lease = runs.claim_step(attachment_scope, "runtime-compute", uuid4(), 120)
            assert attachment_lease is not None
            grant(attachment_id, "run.read")
            run = runs.create(
                authorize(auth_request, application_id, "application.run"),
                run_request,
                str(uuid4()),
            )
            scope = RunScope(environment_id, organization, run.run_id)
            runs.activate(scope, int(run.version), authorized=True)
            lease = runs.claim_step(scope, "runtime-compute", uuid4(), 120)
            assert lease is not None
            grant(run.run_id, "run.read")
            context = authorize(auth_request, run.run_id, "run.read")
            selection = ModelSelection(
                manifest_id=manifest_id, model_id=uuid4(), revision="1",
                capability="text", node_key=node_key,
            )
            capacity = TextCapacityLimits(
                input_tokens=10000, output_tokens=500, context_tokens=10500,
            )
            builder = ContextBuilder(
                tools, results, assets.authorize, skills=resolver, originals=originals,
            )
            attachment_context = authorize(auth_request, attachment_id, "run.read")
            checkpoint = runs.read_checkpoint(
                attachment_context, attachment_id, attachment_lease.step_id,
            )
            prepared = builder.prepare_originals(
                gateway, attachment_context, attachment_lease, selection,
            )
            assert len(prepared) == 1 and prepared[0].body == file.content
            assert checkpoint["admission"]["original_inputs"] == [
                prepared[0].binding.model_dump(mode="json"),
            ]
            with gateway.begin() as connection:
                input_from_run = builder.build(
                    connection, attachment_context, attachment_lease, selection, capacity,
                    profile.budget_scope_id, skill_id, prepared_originals=prepared,
                )
                evidence = input_from_run.payload["evidence"]
                assert isinstance(evidence, list) and len(evidence) == 2
                assert evidence[0] == {
                    "resource_id": str(file.resource_id), "resource_version": file.resource_version,
                    "checksum": file.checksum, "media_type": file.media_type,
                    "content": file.content,
                }
                with pytest.raises(ContentFailure, match="正文与固定摘要"):
                    builder.build(
                        connection, attachment_context, attachment_lease, selection, capacity,
                        profile.budget_scope_id, skill_id,
                        prepared_originals=(replace(prepared[0], body="SIMULATED不同正文"),),
                    )

            with gateway.begin() as connection:
                attached = builder.build(
                    connection, context, lease, selection, capacity, profile.budget_scope_id,
                    skill_id, skill_file_paths=(file.path,),
                )
                evidence = attached.payload["evidence"]
                assert isinstance(evidence, list) and len(evidence) == 2
                assert evidence[1] == {
                    "asset_revision_id": str(revision_id), "file_path": file.path,
                    "resource_id": str(file.resource_id), "resource_version": file.resource_version,
                    "checksum": file.checksum, "content": file.content,
                }
            source = {
                "environment": environment_id, "organization": organization, "source": source_id,
            }
            with owner.begin() as connection:
                connection.execute(text("""
                    UPDATE content.source_current SET active=false,revision=revision+1
                    WHERE environment_id=:environment AND organization_id=:organization
                      AND source_id=:source
                """), source)
            with gateway.begin() as connection, pytest.raises(ContentFailure, match="来源版本"):
                builder.build(
                    connection, attachment_context, attachment_lease, selection, capacity,
                    profile.budget_scope_id, skill_id, prepared_originals=prepared,
                )
            blocked_run = client.post(
                "/api/v1/runs", json=attachment_body,
                headers={**headers, "Idempotency-Key": str(uuid4())},
            )
            assert blocked_run.status_code == 403, blocked_run.text
            assert blocked_run.json()["code"] == "SOURCE_VERSION_DENIED"
            with gateway.begin() as connection:
                entry = builder.build(
                    connection, context, lease, selection, capacity, profile.budget_scope_id,
                    skill_id,
                )
                evidence = entry.payload["evidence"]
                assert isinstance(evidence, list) and len(evidence) == 1
                with pytest.raises(ContentFailure, match="来源版本"):
                    builder.build(
                        connection, context, lease, selection, capacity, profile.budget_scope_id,
                        skill_id, skill_file_paths=(file.path,),
                    )
            denied = client.get(path, headers=headers)
            assert denied.status_code == 403 and denied.json()["code"] == "SOURCE_VERSION_DENIED"
            export_url = f"/api/v1/skills/{skill_id}/export"
            export_request = {"revision": "1", "purpose": profile.purpose}
            denied_export = client.post(export_url, headers=headers, json={
                **export_request, "format": "JSON_PACKAGE",
            })
            assert denied_export.status_code == 403
            permitted_export = client.post(export_url, headers=headers, json={
                **export_request, "format": "SKILL_MD",
            })
            assert permitted_export.status_code == 200, permitted_export.text
            assert "SIMULATED引用原件" in permitted_export.text
            assert file.content not in permitted_export.text
            template = client.post(export_url, headers=headers, json={
                **export_request, "format": "TEMPLATE_MD",
            })
            assert template.status_code == 200 and template.text == "# 交付模板\n\n{{result}}\n"
            with owner.begin() as connection:
                connection.execute(text("""
                    UPDATE content.source_current SET active=true,revision=revision+1
                    WHERE environment_id=:environment AND organization_id=:organization
                      AND source_id=:source
                """), source)
    finally:
        runtime.dispose()
        gateway.dispose()
        asset_engine.dispose()

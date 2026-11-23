import json
import os
import secrets as cursor_secrets
from contextvars import ContextVar
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import JsonValue, SecretStr
from senly.agent.context_builder import ContextBuilder
from senly.agent.skill_bindings import SkillAssetVersion, SkillBinding, SkillPermission
from senly.agent.skills import SkillResolver, skill_files_checksum
from senly.agent.step_executor import AGENT_STEP_OUTPUT, AgentStepExecutor
from senly.agent.tool_registry import AgentRole, ToolRegistry
from senly.assets.api import install_assets
from senly.assets.revisions import AssetService
from senly.contracts.asset_models import AssetPackageFile
from senly.contracts.capability_models import (
    CapabilityEnableInput,
    CapabilityVerificationResult,
)
from senly.contracts.catalog import ToolCatalog
from senly.contracts.metering_models import ModelCallConfiguration
from senly.contracts.models import Authority, BusinessState, CreateRunRequest, RunInput1
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.identity.service import IdentityService
from senly.metering.approval import BudgetApprovalService
from senly.metering.budget import BudgetExceeded
from senly.metering.models import (
    BudgetDefinition,
    CallPreparation,
    HistoricalAttribution,
    PriceDefinition,
    PriceRate,
    UsageEvidence,
)
from senly.metering.queries import MeteringQueries
from senly.metering.store import MeteringStore
from senly.model_gateway.access import ModelAccessDefinition, ModelAccessService
from senly.model_gateway.bindings import ModelBindings, ModelSelection
from senly.model_gateway.cp01 import AgentGatewayRequest, GatewayRequest, ModelGateway
from senly.model_gateway.credential import CredentialRotationService
from senly.model_gateway.errors import ModelInputError
from senly.model_gateway.management import install_model_management
from senly.model_gateway.provider import ProviderInvocation, ProviderTransport
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.tokenizer import (
    PreparedTokenizer,
    TextCapacityLimits,
    TokenizerDefinition,
)
from senly.model_gateway.verification_review import ModelVerificationReviewService
from senly.model_gateway.verification_worker import VERIFICATION_RESULT_SCHEMA
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.cursors import CursorCodec
from senly.runtime.queue import JobLease, RuntimeQueue
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from test_model_api import grant
from test_model_registry import administrator, model_input
from test_provider import SimulatedProvider

from tests.acceptance.asset_support import context_definition, publish_revision, skill_definition
from tests.security.test_request_identity import IdentityEnvironment


def _context(
    scope: RunScope, principal: UUID, resource: UUID, action: str
) -> TrustedExecutionContext:
    return administrator(scope, principal, resource, action)


def _pending_verification(
    scope: RunScope, model_id: UUID, verification_id: UUID, revision: str
) -> CapabilityVerificationResult:
    return CapabilityVerificationResult.model_validate(
        {
            "environment_id": str(scope.environment_id),
            "organization_id": str(scope.organization_id),
            "verification_id": str(verification_id),
            "resource_kind": "MODEL",
            "resource_id": str(model_id),
            "revision": revision,
            "profile_ref": str(uuid4()),
            "run_id": str(scope.run_id),
            "call_ids": [],
            "status": "Pending",
            "checks": [
                {
                    "check_id": "endpoint",
                    "required": True,
                    "status": "Pending",
                    "checked_at": None,
                    "evidence_refs": [],
                    "reason_ref": None,
                    "error": None,
                }
            ],
            "result_ref": None,
            "error": None,
        }
    )


def _published_agent_skill(
    environment: IdentityEnvironment, engine: Engine, schemas: SchemaRegistry,
    budget_scope_id: UUID,
) -> tuple[SkillBinding, AssetPackageFile, AssetPackageFile]:
    record = environment.identity
    membership = record.memberships[0]
    role_id = uuid4()
    environment.identity = record.model_copy(update={
        "memberships": (membership.model_copy(update={"role_ids": [role_id]}),),
        "policy_version": str(int(record.policy_version) + 1),
    })
    environment.store.put_identity(environment.identity)
    organization = membership.organization_id
    grant(environment, organization, "context_profile.create")
    grant(environment, organization, "skill.create")
    assert isinstance(environment.store, PostgresIdentityStore)
    store = environment.store
    asset_engine = create_engine(engine.url.set(username="senly_fr31_assets"), hide_parameters=True)
    try:
        with environment.client() as client:
            app = client.app
            assert isinstance(app, FastAPI)
            identity = app.state.identity_service
            assert isinstance(identity, IdentityService)

            def authorize(
                request: Request, resource: UUID, action: str,
            ) -> TrustedExecutionContext:
                _, token = get_authorization_scheme_param(request.headers.get("Authorization"))
                authenticated = identity.authenticate(
                    request, HTTPAuthorizationCredentials(scheme="Bearer", credentials=token),
                )
                return identity.authorize(authenticated, AccessRequest(
                    environment_id=record.environment_id, organization_id=organization,
                    resource_id=resource, action=action, purpose="SIMULATED-FR07",
                ))

            def read_current(
                request: Request, connection: Connection, context: TrustedExecutionContext,
                resource: UUID, action: str,
            ) -> TrustedExecutionContext:
                current = authorize(request, resource, action)
                require_current_authorization(
                    connection, store, identity, current, resource, action,
                    restricted_locks=True,
                    authenticated_identity=request.state.senly_authenticated_identity,
                )
                return current

            headers = {"Authorization": "Bearer " + environment.token()}
            auth_request = Request({
                "type": "http", "headers": [(b"authorization", headers["Authorization"].encode())],
            })
            assets = AssetService(
                asset_engine, schemas,
                lambda connection, context, resource, action: read_current(
                    auth_request, connection, context, resource, action,
                ),
            )
            install_assets(
                app, assets, authorize,
                lambda request, action: authorize(request, organization, action),
                CursorCodec(SecretStr(cursor_secrets.token_urlsafe(48)), 3600),
                authorize_in_transaction=read_current,
            )

            def permit_release(revision_id: UUID) -> None:
                for action in ("read", "validate", "submit", "review", "publish"):
                    grant(environment, revision_id, f"asset_revision.{action}")

            common = {"owner_id": str(record.principal.principal_id), "revision": "1",
                      "import_ref": None}
            scope_definition = {"purpose": "SIMULATED-FR07", "allowed_roles": [str(role_id)],
                                "budget_scope_id": str(budget_scope_id)}
            profile_created = client.post("/api/v1/context-profiles", json={
                **common, "name": "SIMULATED模型用量上下文",
                "definition": {**context_definition(), **scope_definition,
                               "max_context_tokens": 800, "output_reserved_tokens": 10},
            }, headers={**headers, "Idempotency-Key": str(uuid4())})
            assert profile_created.status_code == 201, profile_created.text
            profile = profile_created.json()
            profile_id = UUID(profile["profile_id"])
            profile_revision = UUID(profile["asset_revision_id"])
            permit_release(profile_revision)
            grant(environment, profile_id, "asset_revision.read")
            grant(environment, profile_id, "context_profile.read")
            publish_revision(client, headers, profile)
            skill_created = client.post("/api/v1/skills", json={
                **common, "name": "SIMULATED模型用量核查",
                "definition": {**skill_definition(profile_id), **scope_definition,
                               "required_permissions": ["context_profile.read"]},
            }, headers={**headers, "Idempotency-Key": str(uuid4())})
            assert skill_created.status_code == 201, skill_created.text
            skill = skill_created.json()
            skill_id = UUID(skill["skill_id"])
            skill_revision = UUID(skill["asset_revision_id"])
            permit_release(skill_revision)
            grant(environment, skill_id, "skill.read")
            grant(environment, skill_id, "skill.update")
            saved = client.post(f"/api/v1/skills/{skill_id}/package", json={
                "content": "SIMULATED模板保持按需读取。", "result": None,
            }, headers={**headers, "Idempotency-Key": str(uuid4())})
            assert saved.status_code == 200, saved.text
            files = [AssetPackageFile.model_validate(item) for item in saved.json()["files"]]
            publish_revision(
                client, headers, skill, [{"resource_id": str(profile_id), "version": "1"}],
            )
            pin = SkillBinding(
                skill=SkillAssetVersion(
                    asset_id=skill_id, revision_id=skill_revision, revision="1",
                    checksum=skill["checksum"],
                ),
                context_profile=SkillAssetVersion(
                    asset_id=profile_id, revision_id=profile_revision, revision="1",
                    checksum=profile["checksum"],
                ),
                files_checksum=skill_files_checksum(files),
                permissions=(
                    SkillPermission(resource_id=profile_id, action="context_profile.read"),
                ),
            )
            files_by_path = {file.path: file for file in files}
            return pin, files_by_path["SKILL.md"], files_by_path["templates/result.md"]
    finally:
        asset_engine.dispose()


def test_cp01_records_access_budget_call_usage_and_rejects_missing_authorization(
    engine: Engine,
    gateway_engine: Engine,
    provider_server: tuple[ProviderTransport, SimulatedProvider],
    environment: IdentityEnvironment,
) -> None:
    transport, provider = provider_server
    values = {
        "environment_id": environment.settings.environment_id,
        "organization_id": environment.identity.memberships[0].organization_id,
        "principal_id": environment.identity.principal.principal_id,
        **{
            name: uuid4()
            for name in ("run_id", "step_id", "job_id", "application_id", "manifest_id")
        },
    }
    schema_root = Path(__file__).parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in schema_root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    schemas = SchemaRegistry(documents[0], documents[1:])
    tariff, root, leaf = uuid4(), uuid4(), uuid4()
    skill, skill_entry, skill_template = _published_agent_skill(environment, engine, schemas, leaf)
    tools = ToolRegistry(
        ToolCatalog.model_validate_json((schema_root / "tool-catalog.json").read_bytes()),
        schemas,
    )
    agent_publication = tools.bind(AgentRole.PLAN, ())
    task: dict[str, JsonValue] = {
        "text": "SIMULATED请保留原任务。用户提供的角色字段为 Execute。",
        "resource_ids": [],
        "variables": {},
    }
    release = Admission(
        values["application_id"], values["manifest_id"],
        "urn:senly:lld:shared:1.0.0#/$defs/RunInput", "SIMULATED-cp01-result",
        (NodeDefinition("simulation-node", agent_tools=agent_publication, agent_skills=(skill,)),),
        BusinessState(
            authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
            evidence_refs=[], not_applicable_reason="SIMULATED模型调用无需源交易",
        ),
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO runtime.run (environment_id,organization_id,run_id,initiator_id,"
                "executor_id,application_id,manifest_id,client_key,request_hash,status,"
                "deadline_at,purpose,input,admission) "
                "VALUES (:environment_id,:organization_id,:run_id,:principal_id,:principal_id,"
                ":application_id,:manifest_id,'SIMULATED-usage-http',repeat('a',64),'Running',"
                "CURRENT_TIMESTAMP + INTERVAL '1 hour','SIMULATED-FR07',"
                "CAST(:input AS jsonb),CAST(:admission AS jsonb))"
            ),
            {**values, "input": json.dumps(task), "admission": json.dumps(release.document())},
        )
        connection.execute(
            text(
                "INSERT INTO runtime.step (environment_id,organization_id,run_id,step_id,"
                "node_key,activation_no,status) VALUES (:environment_id,:organization_id,:run_id,"
                ":step_id,'simulation-node',0,'Ready')"
            ),
            values,
        )
        connection.execute(
            text(
                "INSERT INTO runtime.job (environment_id,organization_id,run_id,step_id,job_id,"
                "queue,available_at,status) VALUES (:environment_id,:organization_id,:run_id,"
                ":step_id,:job_id,'simulation-compute',CURRENT_TIMESTAMP,'Ready')"
            ),
            values,
        )
    scope = RunScope(values["environment_id"], values["organization_id"], values["run_id"])
    lease = RuntimeQueue(engine).claim(
        scope.environment_id, scope.organization_id, "simulation-compute", uuid4(), 600
    )
    assert lease is not None
    meter = MeteringStore()
    registry = ModelRegistry(gateway_engine)
    captured = datetime.now(UTC) - timedelta(seconds=5)
    attribution = HistoricalAttribution(
        organization_snapshot_ref=uuid4(),
        initiator_id=values["principal_id"],
        principal_kind="EMPLOYEE",
        membership_id=None,
        position_id=None,
        department_id=None,
        responsible_employee_id=None,
        cost_center_id=None,
        source_ref=uuid4(),
        source_version="SIMULATED-identity-1",
        captured_at=captured,
    )
    with engine.begin() as connection:
        for scope_id, parent, limit in ((root, None, "10"), (leaf, root, "10")):
            meter.create_budget(
                connection,
                scope,
                BudgetDefinition(
                    scope_id=scope_id,
                    parent_scope_id=parent,
                    currency="CNY",
                    limit_amount=Decimal(limit),
                    confirmed_amount=Decimal(0),
                    reserved_amount=Decimal(0),
                    valid_from=captured - timedelta(days=1),
                    valid_until=captured + timedelta(days=1),
                    approval_ref=uuid4(),
                ),
                values["principal_id"],
                "SIMULATED预算批准",
            )
        meter.register_price(
            connection,
            scope,
            PriceDefinition(
                pricing_version=tariff,
                currency="CNY",
                source_ref=uuid4(),
                source_version="SIMULATED-cp01-price-1",
                usage_mapping_ref=uuid4(),
                rates=(
                    PriceRate(
                        source_field="request_count",
                        native_unit="request",
                        unit_amount=Decimal("1"),
                        unit_quantity=Decimal("1"),
                    ),
                ),
                rounding="ROUND_HALF_EVEN",
            ),
        )
        meter.bind_run(connection, scope, leaf, attribution)
    actor = values["principal_id"]
    endpoint = transport.endpoint.model_copy(
        update={
            "environment_id": scope.environment_id,
            "organization_id": scope.organization_id,
            "credential_purpose": "cp01.model_call",
        }
    )
    model = registry.create(
        _context(scope, actor, scope.organization_id, "model.create"),
        model_input(endpoint.endpoint_ref, tariff, actor),
        "SIMULATED-cp01-model",
    )
    with gateway_engine.begin() as connection:
        with pytest.raises(ModelInputError, match="尚未启用"):
            ModelBindings(registry, RuntimeQueue(gateway_engine)).bind(
                connection,
                lease,
                ModelSelection(
                    manifest_id=values["manifest_id"],
                    node_key="simulation-node",
                    capability="LLM",
                    model_id=model.model_id,
                    revision="1",
                ),
            )
    grant(environment, model.model_id, "model.call")
    grant(environment, model.model_id, "usage.read")
    grant(environment, scope.run_id, "run.read")
    client = environment.client()
    app = client.app
    assert isinstance(app, FastAPI)
    identity = app.state.identity_service
    assert isinstance(identity, IdentityService)
    assert isinstance(environment.store, PostgresIdentityStore)
    store = environment.store
    request_authentication = ContextVar[AuthenticatedIdentity]("review-request-authentication")

    def authorize(request: Request, resource: UUID, action: str) -> TrustedExecutionContext:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        authenticated = identity.authenticate(request, credentials)
        request_authentication.set(authenticated)
        return identity.authorize(
            authenticated,
            AccessRequest(
                environment_id=scope.environment_id,
                organization_id=scope.organization_id,
                resource_id=resource,
                action=action,
                purpose="SIMULATED-FR07",
            ),
        )

    def collection(request: Request, action: str) -> TrustedExecutionContext:
        return authorize(request, scope.organization_id, action)

    token = environment.token()
    auth_request = Request(
        {"type": "http", "headers": [(b"authorization", ("Bearer " + token).encode())]}
    )
    gate_context = authorize(auth_request, model.model_id, "model.call")
    authenticated = auth_request.state.senly_authenticated_identity
    audit = AuditStore(schemas)
    registry.audit = audit

    def review_authority(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
    ) -> None:
        require_current_authorization(
            connection,
            store,
            identity,
            context,
            resource,
            action,
            restricted_locks=True,
            authenticated_identity=request_authentication.get(),
        )

    install_model_management(
        app,
        registry,
        BudgetApprovalService(
            gateway_engine,
            lambda connection, context, resource, action: require_current_authorization(
                connection,
                store,
                identity,
                context,
                resource,
                action,
                restricted_locks=True,
                authenticated_identity=authenticated,
            ),
        ),
        MeteringQueries(gateway_engine),
        ModelAccessService(gateway_engine, audit),
        CredentialRotationService(gateway_engine, audit),
        authorize,
        collection,
        verification_reviews=ModelVerificationReviewService(
            gateway_engine, registry, schemas, review_authority
        ),
    )
    verification_id = uuid4()
    pending = _pending_verification(scope, model.model_id, verification_id, "1")
    registry.record_verification(
        _context(scope, actor, model.model_id, "model.verify"), pending, frozenset({"endpoint"})
    )
    credential_version = SecretVersion(
        credential_ref=model.definition.credential_ref,
        version_id=uuid4(),
        environment_id=scope.environment_id,
        consumer_ids=frozenset({uuid4()}),
        purpose="cp01.model_call",
        valid_from=datetime.now(UTC) - timedelta(minutes=1),
        valid_until=datetime.now(UTC) + timedelta(hours=1),
        revoked_at=None,
        value=provider.credential,
    )
    secrets = SimulatedSecretProvider(
        next(iter(credential_version.consumer_ids)), (credential_version,)
    )
    credential = secrets.resolve(
        model.definition.credential_ref, scope.environment_id, endpoint.credential_purpose
    )
    bindings = ModelBindings(registry, RuntimeQueue(gateway_engine))
    selection = ModelSelection(
        manifest_id=values["manifest_id"],
        node_key="simulation-node",
        capability="LLM",
        model_id=model.model_id,
        revision="1",
    )
    with gateway_engine.begin() as connection:
        verified_model = bindings.verification_candidate(connection, lease, selection)
    definition = verified_model.definition
    configuration = ModelCallConfiguration(
        model_id=model.model_id,
        model_revision=selection.revision,
        model_version=definition.model_version,
        configuration_ref=verified_model.configuration_ref,
        pricing_version=definition.pricing_version,
        provider=definition.provider,
        endpoint_ref=definition.endpoint_ref,
        region=definition.region,
        credential_ref=definition.credential_ref,
        credential_version=credential.version_id,
    )
    call = CallPreparation(
        call_id=uuid4(),
        run_id=scope.run_id,
        step_id=lease.step_id,
        invocation_key="SIMULATED-cp01-verification",
        request_hash="c" * 64,
        original_call_id=None,
        executor_id=actor,
        model_id=model.model_id,
        model_revision=1,
        model_version=model.definition.model_version,
        pricing_version=tariff,
        trace_id=uuid4(),
        span_id=uuid4(),
        configuration=configuration.model_dump(mode="json"),
        native_unit="request",
        currency="CNY",
        reservation_amount=Decimal("1"),
    )
    with engine.begin() as connection:
        meter.prepare(connection, scope, call)
        meter.begin_send(connection, scope, call.call_id)
    verification_invocation = transport.invoke(
        ProviderInvocation(
            call_id=call.call_id,
            model_version=call.model_version,
            capability="LLM",
            input={"text": "SIMULATED验证调用"},
            max_output_units=10,
            trace_id=call.trace_id.hex,
            span_id=call.span_id.hex[:16],
            initiator_id=actor,
            executor_id=actor,
            run_id=scope.run_id,
            step_id=lease.step_id,
        ),
        credential.value,
    )
    assert verification_invocation.status == "Completed"
    assert verification_invocation.provider_request_id is not None
    with engine.begin() as connection:
        response_ref = registry.record_response(
            connection, scope.environment_id, scope.organization_id, verification_invocation
        )
        metered = meter.apply_evidence(
            connection,
            scope,
            call.call_id,
            UsageEvidence(
                source_key=verification_invocation.source_key,
                kind="USAGE",
                evidence_ref=response_ref,
                actor_id=actor,
                reason="SIMULATED验证回执",
                provider_request_id=verification_invocation.provider_request_id,
                send_state="Sent",
                usage_state="Known",
                native_usage=verification_invocation.native_usage,
                input_units=None,
                output_units=None,
                actual_amount=None,
                currency="CNY",
                raw_usage=verification_invocation.raw_usage,
                settlement_amount=None,
            ),
            0,
        )
    assert metered["usage_state"] == "Known"
    assert metered["actual_amount"] == Decimal("1")
    verification_result_ref = uuid4()
    passed = CapabilityVerificationResult.model_validate(
        {
            **pending.model_dump(mode="json"),
            "call_ids": [str(call.call_id)],
            "status": "Passed",
            "result_ref": str(verification_result_ref),
            "checks": [
                {
                    "check_id": "endpoint",
                    "required": True,
                    "status": "Passed",
                    "checked_at": datetime.now(UTC).isoformat(),
                    "evidence_refs": [str(response_ref)],
                    "reason_ref": None,
                    "error": None,
                }
            ],
        }
    )
    with engine.begin() as connection:
        ResultStore(schemas, {VERIFICATION_RESULT_SCHEMA: "1.0.0"}).save(
            connection,
            scope,
            result_ref=verification_result_ref,
            resource_type="step_output",
            object_id=lease.step_id,
            version=1,
            schema_id=VERIFICATION_RESULT_SCHEMA,
            schema_version="1.0.0",
            content=passed.model_dump(mode="json"),
        )
    verified = registry.record_verification(
        _context(scope, actor, model.model_id, "model.verify"), passed, frozenset({"endpoint"})
    )
    grant(environment, model.model_id, "model.read")
    review_path = f"/api/v1/models/{model.model_id}/verifications/{verification_id}/review"
    original_headers = {"Authorization": "Bearer " + token, "Idempotency-Key": "SIMULATED-review"}
    review_body = {
        "verification_id": str(verification_id),
        "decision": "CONFIRM",
        "reason": "SIMULATED复核原供应商回执与计量",
        "confirmed": True,
        "expected_version": verified.version,
    }
    forbidden = client.post(review_path, headers=original_headers, json=review_body)
    assert forbidden.status_code == 403
    grant(environment, model.model_id, "model.verification.review")
    attempted = client.post(review_path, headers=original_headers, json=review_body)
    assert attempted.status_code == 403
    reviewer_id = uuid4()
    reviewer = environment.identity.model_copy(
        update={
            "subject": f"SIMULATED-model-reviewer-{reviewer_id}",
            "principal": environment.identity.principal.model_copy(
                update={"principal_id": reviewer_id, "display_name": "SIMULATED模型复核员工"}
            ),
            "memberships": tuple(
                membership.model_copy(update={"membership_id": uuid4()})
                for membership in environment.identity.memberships
            ),
            "grants": tuple(
                item.model_copy(update={"grant_id": uuid4()})
                for item in environment.identity.grants
                if item.resource_id == model.model_id
                and item.action in {"model.read", "model.verification.review"}
            ),
        },
    )
    environment.store.put_identity(reviewer)
    review_headers = {
        "Authorization": "Bearer " + environment.token(sub=reviewer.subject),
        "Idempotency-Key": "SIMULATED-review",
    }
    missing_review = client.get(review_path, headers=review_headers)
    assert missing_review.status_code == 404
    response = client.post(review_path, headers=review_headers, json=review_body)
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["verification_id"] == str(verification_id)
    assert review["run_id"] == str(scope.run_id)
    assert review["actor_id"] == str(reviewer_id)
    assert review["version"] == str(int(verified.version) + 1)
    assert response.headers["etag"] == f'"{review["version"]}"'
    assert client.get(review_path, headers=review_headers).json() == review
    assert client.post(review_path, headers=review_headers, json=review_body).json() == review
    stale = client.post(
        review_path,
        headers={**review_headers, "Idempotency-Key": "SIMULATED-second-review"},
        json=review_body,
    )
    assert stale.status_code == 409
    actual_verification = client.get(
        f"/api/v1/models/{model.model_id}/verifications", headers=review_headers
    )
    assert actual_verification.status_code == 200
    assert actual_verification.json() == [passed.model_dump(mode="json")]
    with gateway_engine.begin() as connection:
        registry.set_scope(connection, scope.environment_id, scope.organization_id)
        emitted = connection.execute(
            text(
                "SELECT aggregate_version,payload_ref FROM runtime.outbox "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND aggregate_id=:model AND event_type='model.verification.reviewed'"
            ),
            {"environment": scope.environment_id, "organization": scope.organization_id,
             "model": model.model_id},
        ).one()
        assert emitted.aggregate_version == int(review["version"])
        assert str(emitted.payload_ref) == review["review_id"]
        audited_run = connection.execute(
            text(
                "SELECT run_id FROM governance.audit_event WHERE environment_id=:environment "
                "AND organization_id=:organization AND resource_id=:model "
                "AND event_type='model_verification_reviewed'"
            ),
            {"environment": scope.environment_id, "organization": scope.organization_id,
             "model": model.model_id},
        ).scalar_one()
        assert audited_run == scope.run_id
    enabled = registry.enable(
        _context(scope, actor, model.model_id, "model.enable"),
        model.model_id,
        CapabilityEnableInput(
            revision="1",
            verification_ref=verification_id,
            scope_ref=uuid4(),
            policy_ref=uuid4(),
            reason="SIMULATED启用依据",
        ),
        review["version"],
        "SIMULATED-cp01-enable",
    )
    assert enabled.status.value == "Enabled"
    access = ModelAccessService(gateway_engine)
    definition = ModelAccessDefinition(
        model_id=model.model_id,
        model_revision=1,
        consumer_kind="APPLICATION",
        consumer_id=uuid4(),
        application_id=values["application_id"],
        environment="PRODUCTION",
        purpose="SIMULATED-FR07",
        actions=["model.call"],
        scope_ref=uuid4(),
        budget_scope_id=leaf,
        quota_policy_ref=uuid4(),
        valid_from=datetime.now(UTC) - timedelta(minutes=1),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        reason="SIMULATED模型调用授权",
    )
    def approve_access(candidate: ModelAccessDefinition, case: str) -> None:
        requested = access.request(
            _context(scope, actor, model.model_id, "model.access.request"),
            candidate,
            f"SIMULATED-cp01-access-{case}",
        )
        access.decide(
            _context(scope, uuid4(), requested.access_id, "model.access.approve"),
            requested.access_id,
            decision="APPROVE",
            expected_version=requested.version,
            reason="SIMULATED独立审批",
            key=f"SIMULATED-cp01-approve-{case}",
        )

    approve_access(definition.model_copy(update={"model_revision": 2}), "other-revision")
    approve_access(definition.model_copy(update={"budget_scope_id": root}), "other-budget")
    tokenizer_definition = TokenizerDefinition(
        tokenizer_ref=uuid4(),
        encoding_name="cl100k_base",
        library_version="0.14.0",
        source_ref=uuid4(),
        source_version="SIMULATED-tokenizer-20261111-v1",
    )
    policies: list[UUID] = []
    gateway = ModelGateway(
        gateway_engine,
        registry,
        bindings,
        meter,
        access,
        CredentialRotationService(gateway_engine),
        authorize=lambda connection, context, resource, action: require_current_authorization(
            connection,
            store,
            identity,
            context,
            resource,
            action,
            restricted_locks=True,
            authenticated_identity=authenticated,
        ),
        endpoint_for=lambda bound: endpoint,
        tokenizer_for=lambda bound: PreparedTokenizer(
            tokenizer_definition, Path(os.environ["TIKTOKEN_CACHE_DIR"])
        ),
        secrets=secrets,
        policy_guard=lambda connection, context, model: policies.append(model.model_id),
        transport_for=lambda value: transport,
        queries=MeteringQueries(gateway_engine),
    )
    request = GatewayRequest(
        selection=selection,
        application_id=values["application_id"],
        purpose="SIMULATED-FR07",
        invocation_key="SIMULATED-cp01-call",
        input={"text": "SIMULATED统一出口"},
        serialized_input='{"text":"SIMULATED统一出口"}',
        max_output_tokens=10,
        capacity=TextCapacityLimits(input_tokens=100, output_tokens=10, context_tokens=110),
        budget_scope_id=leaf,
        currency="CNY",
        reservation_amount=Decimal("1"),
        attribution=attribution,
    )
    changed_payload = request.model_copy(update={"input": {"text": "SIMULATED不同上下文"}})
    with pytest.raises(ModelInputError, match="容量核算正文与模型输入不一致"):
        gateway.invoke(gate_context, lease, changed_payload)
    assert len(provider.requests) == 1

    gate_context = authorize(auth_request, model.model_id, "model.call")
    with pytest.raises(PermissionError, match="有效的模型调用授权"):
        gateway.invoke(gate_context, lease, request)
    assert len(provider.requests) == 1
    assert not policies
    approve_access(definition, "matching")

    result = gateway.invoke(gate_context, lease, request)
    assert result.replayed is False
    assert result.call.send_state.value == "Sent"
    assert result.call.usage_state.value == "Known"
    assert result.call.configuration.pricing_version == tariff
    assert policies == [model.model_id]
    assert result.call.actual_amount == "1.00000000"
    grant(environment, result.call.call_id, "usage.read")
    headers = {"Authorization": "Bearer " + token}
    detail = client.get(f"/api/v1/usage/calls/{result.call.call_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["call_id"] == str(result.call.call_id)
    assert detail.json()["actual_amount"] == "1.00000000"
    updated = environment.identity.model_copy(
        update={
            "policy_version": str(int(environment.identity.policy_version) + 1),
            "grants": tuple(
                item
                for item in environment.identity.grants
                if not (item.resource_id == result.call.call_id and item.action == "usage.read")
            ),
        }
    )
    environment.store.put_identity(updated)
    environment.identity = updated
    assert (
        client.get(f"/api/v1/usage/calls/{result.call.call_id}", headers=headers).status_code == 403
    )
    gate_context = authorize(auth_request, model.model_id, "model.call")
    repeated = gateway.invoke(gate_context, lease, request)
    assert repeated.replayed is True and repeated.call.call_id == result.call.call_id
    budget = access.list_records(
        _context(scope, actor, model.model_id, "model.access.request"),
        model_id=model.model_id,
    )
    assert budget[0].status == "Authorized"
    assert len(provider.requests) == 1 + 1
    with engine.begin() as connection:
        remaining = (
            connection.execute(
                text(
                    "SELECT limit_amount,reserved_amount,confirmed_amount FROM "
                    "metering.budget_scope WHERE scope_id=:leaf"
                ),
                {"leaf": leaf},
            )
            .mappings()
            .one()
        )
    assert remaining["reserved_amount"] == Decimal(0)
    assert remaining["confirmed_amount"] == Decimal(2)

    blocked = request.model_copy(
        update={"invocation_key": "SIMULATED-cp01-budget-blocked", "reservation_amount": Decimal(9)}
    )
    with pytest.raises(BudgetExceeded):
        gateway.invoke(gate_context, lease, blocked)
    assert len(provider.requests) == 2

    def authorize_context(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        current = identity.authorize(authenticated, AccessRequest(
            environment_id=context.environment_id, organization_id=context.organization_id,
            resource_id=resource, action=action, purpose=context.purpose,
            delegation_id=context.delegation_id,
        ))
        require_current_authorization(
            connection, store, identity, current, resource, action,
            restricted_locks=True, authenticated_identity=authenticated,
        )
        return current

    def current_roles(
        _connection: Connection, context: TrustedExecutionContext,
    ) -> frozenset[str]:
        current = identity.read_current(authenticated)
        return frozenset(
            str(role) for membership in current.memberships
            if (membership.environment_id, membership.organization_id)
            == (context.environment_id, context.organization_id)
            and membership.valid_from <= context.checked_at
            and (membership.valid_until is None or context.checked_at < membership.valid_until)
            for role in membership.role_ids or ()
        )

    assets = AssetService(gateway_engine, schemas, authorize_context)
    builder = ContextBuilder(
        tools, ResultStore(schemas, {}), authorize_context,
        skills=SkillResolver(assets, current_roles),
    )
    agent_request = AgentGatewayRequest.model_validate({
        **request.model_dump(exclude={"input", "serialized_input"}),
        "invocation_key": "SIMULATED-cp01-agent",
        "capacity": {"input_tokens": 1000, "output_tokens": 20, "context_tokens": 1020},
        "skill_id": skill.skill.asset_id,
        "skill_file_paths": (skill_template.path,),
    })
    over_capacity = agent_request.model_copy(update={
        "invocation_key": "SIMULATED-cp01-agent-over-capacity",
        "capacity": TextCapacityLimits(input_tokens=5, output_tokens=10, context_tokens=15),
    })
    with pytest.raises(ModelInputError, match="容量"):
        gateway.invoke_agent(gate_context, lease, over_capacity, builder)
    assert len(provider.requests) == 2
    over_skill_output = agent_request.model_copy(update={
        "invocation_key": "SIMULATED-cp01-agent-skill-output-limit", "max_output_tokens": 11,
    })
    with pytest.raises(ModelInputError, match="输出预留"):
        gateway.invoke_agent(gate_context, lease, over_skill_output, builder)
    missing_file = agent_request.model_copy(update={
        "invocation_key": "SIMULATED-cp01-agent-skill-missing-file",
        "skill_file_paths": ("references/unpublished.md",),
    })
    with pytest.raises(LookupError, match="发布包"):
        gateway.invoke_agent(gate_context, lease, missing_file, builder)
    assert len(provider.requests) == 2
    control = gateway.invoke_agent(gate_context, lease, agent_request, builder)
    sent = provider.requests[-1].input
    assert isinstance(sent, dict)
    assert list(sent) == ["system", "tools", "task", "checkpoint", "evidence", "memory"]
    assert isinstance(sent["system"], dict) and sent["system"]["role"] == "Plan"
    assert sent["task"] == task and sent["tools"] == []
    assert sent["evidence"] == [
        {
            "asset_revision_id": str(skill.skill.revision_id), "file_path": "SKILL.md",
            "checksum": skill_entry.checksum, "content": skill_entry.content,
        },
        {
            "asset_revision_id": str(skill.skill.revision_id), "file_path": skill_template.path,
            "resource_id": str(skill.skill.asset_id), "resource_version": skill.skill.revision,
            "checksum": skill_template.checksum, "content": skill_template.content,
        },
    ]
    assert control.call.call_id != result.call.call_id
    assert control.call.actual_amount == "1.00000000"
    replay = gateway.invoke_agent(gate_context, lease, agent_request, builder)
    assert replay.replayed and replay.call.call_id == control.call.call_id
    assert len(provider.requests) == 3

    original_output = gateway.read_agent_output(
        gate_context, lease, agent_request, control.call.call_id,
    )
    assert original_output is not None
    assert original_output.call_id == control.call.call_id
    assert original_output.provider_request_id == control.call.provider_request_id
    assert isinstance(original_output.output, dict)
    assert original_output.output["received"] == sent
    assert original_output.output["mode"] == "SIMULATED"
    assert gateway.read_agent_output(
        gate_context, lease, agent_request, replay.call.call_id,
    ) == original_output
    assert len(provider.requests) == 3
    with pytest.raises(PermissionError, match="原调用"):
        gateway.read_agent_output(gate_context, lease, agent_request, result.call.call_id)
    with pytest.raises(PermissionError, match="原调用"):
        gateway.read_agent_output(
            gate_context, lease.model_copy(update={"step_id": uuid4()}),
            agent_request, control.call.call_id,
        )

    with engine.connect() as connection:
        blocked_calls = connection.execute(
            text(
                "SELECT count(*) FROM metering.model_call WHERE environment_id=:environment "
                "AND organization_id=:organization AND run_id=:run "
                "AND invocation_key IN (:budget_key, :capacity_key, :skill_capacity_key, :file_key)"
            ),
            {
                "environment": scope.environment_id,
                "organization": scope.organization_id,
                "run": scope.run_id,
                "budget_key": blocked.invocation_key,
                "capacity_key": over_capacity.invocation_key,
                "skill_capacity_key": over_skill_output.invocation_key,
                "file_key": missing_file.invocation_key,
            },
        ).scalar_one()
    assert blocked_calls == 0

    with pytest.raises(PermissionError):
        with engine.begin() as connection:
            access.require(
                connection,
                gate_context,
                model_id=model.model_id,
                model_revision=1,
                application_id=values["application_id"],
                budget_scope_id=leaf,
                purpose="SIMULATED-other-purpose",
            )

    execution_release = replace(
        release, manifest_id=uuid4(),
        input_schema_ref="urn:senly:lld:runtime:1.0.0#/$defs/SchemaDebugVariables",
        nodes=(
            *release.nodes,
            NodeDefinition("record", dependencies=("simulation-node",),
                           agent_tools=agent_publication),
            NodeDefinition("receive", dependencies=("record",)),
        ),
    )
    runtime_results = ResultStore(schemas.for_resource("urn:senly:lld:shared:1.0.0"), {
        "urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0",
    })
    runtime = RunService(
        StreamStore(engine, runtime_results, timedelta(hours=1)),
        SimulatedManifestProvider({execution_release.manifest_id: execution_release}),
        mode="SIMULATED",
    )
    worker = AgentStepExecutor(runtime, gateway, builder)
    grant(environment, execution_release.application_id, "application.run")
    launch = CreateRunRequest(
        application_id=execution_release.application_id, manifest_id=execution_release.manifest_id,
        input=RunInput1.model_validate(task), purpose=gate_context.purpose,
        deadline_at=datetime.now(UTC) + timedelta(minutes=5), session_id=uuid4(),
    )

    def start_node(key: str) -> tuple[RunScope, JobLease, TrustedExecutionContext]:
        run_context = authorize(auth_request, execution_release.application_id, "application.run")
        original = runtime.create(run_context, launch, key)
        original_scope = RunScope(
            original.environment_id, original.organization_id, original.run_id,
        )
        runtime.activate(original_scope, int(original.version), authorized=True)
        active = runtime.claim_step(original_scope, "runtime-compute", uuid4(), 60)
        assert active is not None
        grant(environment, original.run_id, "run.read")
        authority = authorize(auth_request, model.model_id, "model.call")
        return original_scope, active, authority

    original_scope, active, authority = start_node("SIMULATED-agent-worker")
    worker_request = agent_request.model_copy(update={
        "selection": agent_request.selection.model_copy(update={
            "manifest_id": execution_release.manifest_id,
        }),
        "invocation_key": "SIMULATED-agent-runtime-step",
    })
    completed = worker.execute(authority, active, worker_request, request_id=uuid4())
    assert completed.run.run_id == original_scope.run_id
    assert completed.call.step_id == active.step_id
    assert completed.call.send_state.value == "Sent"
    assert completed.result_ref is not None
    with engine.begin() as connection:
        body = runtime_results.read(connection, original_scope, completed.result_ref)
        assert str(body.schema_id) == AGENT_STEP_OUTPUT
        assert body.content["call_id"] == str(completed.call.call_id)
        assert body.content["provider_request_id"] == completed.call.provider_request_id
        assert body.content["output"]["received"]["task"] == task
    with pytest.raises(ValueError, match="执行资格"):
        worker.execute(authority, active, worker_request, request_id=uuid4())
    assert len(provider.requests) == 4

    record = runtime.claim_step(original_scope, "runtime-compute", uuid4(), 60)
    assert record is not None and record.step_id != active.step_id
    record_request = worker_request.model_copy(update={
        "selection": worker_request.selection.model_copy(update={"node_key": "record"}),
        "invocation_key": "SIMULATED-agent-runtime-readback",
        "capacity": TextCapacityLimits(input_tokens=3000, output_tokens=20, context_tokens=3020),
        "skill_id": None,
        "skill_file_paths": (),
    })
    with pytest.raises(IdentityFailure, match="资源访问未经授权"):
        worker.execute(authority, record, record_request, request_id=uuid4())
    assert len(provider.requests) == 4
    grant(environment, active.step_id, "result.read")
    authority = authorize(auth_request, model.model_id, "model.call")
    consumed = worker.execute(authority, record, record_request, request_id=uuid4())
    assert consumed.run.run_id == original_scope.run_id
    assert consumed.result_ref is not None and consumed.result_ref != completed.result_ref
    downstream = provider.requests[-1].input
    assert isinstance(downstream, dict)
    assert downstream["checkpoint"] == {
        "dependencies": [{
            "node_key": "simulation-node",
            "status": "Succeeded",
            "result": body.model_dump(mode="json"),
        }],
        "decisions": [],
    }
    assert runtime.claim_step(original_scope, "runtime-compute", uuid4(), 60) is not None

    running_scope, active, authority = start_node("SIMULATED-agent-worker-unsettled")
    provider.fail_status = 503
    unconfirmed = worker.execute(authority, active, worker_request, request_id=uuid4())
    provider.fail_status = None
    assert unconfirmed.run.run_id == running_scope.run_id
    assert unconfirmed.call.send_state.value == "SendUnknown"
    assert unconfirmed.run.execution_state.value == "Failed"
    assert unconfirmed.result_ref is None
    assert runtime.claim_step(running_scope, "runtime-compute", uuid4(), 60) is None
    assert len(provider.requests) == 6

    grant(environment, model.model_id, "model.disable")
    grant(environment, control.call.call_id, "usage.read")
    disabled = client.post(
        f"/api/v1/models/{model.model_id}/disable",
        headers={
            **headers,
            "If-Match": f'"{enabled.version}"',
            "Idempotency-Key": "SIMULATED-cp01-emergency-stop",
        },
        json={
            "revision": enabled.revision,
            "mode": "EMERGENCY",
            "scope_ref": str(uuid4()),
            "policy_ref": str(uuid4()),
            "impact_snapshot_ref": str(uuid4()),
            "effective_at": None,
            "existing_run_set_ref": None,
            "continuation_policy_ref": None,
            "owner_id": str(actor),
            "reason": "SIMULATED立即停止模型发送",
        },
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "Disabled"
    gate_context = authorize(auth_request, model.model_id, "model.call")
    with pytest.raises(ModelInputError, match="当前模型已经停用"):
        gateway.invoke(
            gate_context,
            lease,
            request.model_copy(update={"invocation_key": "SIMULATED-cp01-after-stop"}),
        )
    assert len(provider.requests) == 6
    prior_charge = client.get(f"/api/v1/usage/calls/{control.call.call_id}", headers=headers)
    assert prior_charge.status_code == 200, prior_charge.text
    assert prior_charge.json()["actual_amount"] == "1.00000000"

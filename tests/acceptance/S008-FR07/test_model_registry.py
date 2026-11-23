import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from senly.contracts.capability_models import (
    CapabilityEnableInput,
    CapabilityVerificationResult,
    ModelCapability,
    ModelConfiguration,
    ModelCreateInput,
    ModelDisableInput,
    ModelPatchInput,
)
from senly.contracts.metering_models import ModelCallConfiguration
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import TrustedExecutionContext
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.metering.models import PriceDefinition, PriceRate, UsageEvidence
from senly.model_gateway.bindings import ModelBindings, ModelSelection
from senly.model_gateway.provider import ProviderInvocation, ProviderTransport
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.verification_worker import VERIFICATION_RESULT_SCHEMA
from senly.runtime.queue import JobLease, RuntimeQueue
from senly.runtime.results import ResultStore, RunScope
from sqlalchemy import text
from sqlalchemy.engine import Engine
from test_metering_store import accounting_scenario
from test_provider import SimulatedProvider


def administrator(
    scope: RunScope, principal: UUID, resource: UUID, action: str
) -> TrustedExecutionContext:
    return TrustedExecutionContext(
        environment_id=scope.environment_id,
        organization_id=scope.organization_id,
        resource_id=resource,
        action=action,
        purpose="SIMULATED-FR07",
        initiator_id=principal,
        executor_id=principal,
        department_id=None,
        responsible_employee_id=None,
        cost_center_id=None,
        budget_scope_id=None,
        delegation_id=None,
        delegation_approval_ref=None,
        grant_id=uuid4(),
        approval_ref=uuid4(),
        policy_version="1",
        initiator_policy_version="1",
        checked_at=datetime.now(UTC),
    )


def model_input(endpoint: UUID, price: UUID, owner: UUID) -> ModelCreateInput:
    return ModelCreateInput(
        name="SIMULATED模型服务",
        owner_id=owner,
        definition=ModelConfiguration(
            provider="SIMULATED-native-model-service",
            model_version="SIMULATED-model-v1",
            endpoint_ref=endpoint,
            region="SIMULATED-local",
            credential_ref=uuid4(),
            auth_policy_ref=uuid4(),
            capabilities=[
                ModelCapability(
                    name="LLM",
                    input_schema_ref=uuid4(),
                    output_schema_ref=uuid4(),
                    limits_ref=uuid4(),
                )
            ],
            input_limits_ref=uuid4(),
            output_limits_ref=uuid4(),
            usage_schema_ref=uuid4(),
            usage_mapping_ref=uuid4(),
            pricing_version=price,
            native_unit="request",
            data_policy_ref=uuid4(),
            retention_policy_id=uuid4(),
            service_objective_ref=uuid4(),
            timeout_ms=5000,
        ),
    )


def test_model_registration_and_revision_update_are_durable_and_idempotent(
    engine: Engine, gateway_engine: Engine
) -> None:
    _, scope, _, request, _, _ = accounting_scenario(engine)
    registry = ModelRegistry(gateway_engine)
    create = administrator(scope, request.executor_id, scope.organization_id, "model.create")
    definition = model_input(uuid4(), request.pricing_version, request.executor_id)
    first = registry.create(create, definition, "SIMULATED-create-model")
    duplicate = registry.create(create, definition, "SIMULATED-create-model")
    assert duplicate.model_id == first.model_id
    assert first.status.value == "Draft" and first.active_configuration is None
    update = administrator(scope, request.executor_id, first.model_id, "model.update")
    changed_definition = definition.definition.model_copy(
        update={"model_version": "SIMULATED-model-v2"}
    )
    changed = registry.patch(
        update,
        first.model_id,
        ModelPatchInput(definition=changed_definition),
        "1",
        "SIMULATED-revision",
    )
    assert changed.revision == "2" and changed.version == "2"
    assert changed.verification_state.value == "NOT_RUN" and changed.active_configuration is None
    gateway_engine.dispose()
    current = registry.get(
        administrator(scope, request.executor_id, first.model_id, "model.read"), first.model_id
    )
    assert current.definition.model_version == "SIMULATED-model-v2"
    with pytest.raises(PermissionError):
        registry.get(update, first.model_id)
    with pytest.raises(ValueError, match="版本"):
        registry.patch(
            update, first.model_id, ModelPatchInput(name="SIMULATED名称"), "1", str(uuid4())
        )


def test_model_verification_actual_http_usage_enables_exact_revision_and_preserves_old_binding(
    engine: Engine,
    gateway_engine: Engine,
    provider_server: tuple[ProviderTransport, SimulatedProvider],
) -> None:
    transport, source = provider_server
    meter, scope, lease, prepared, _, _ = accounting_scenario(engine)
    tariff = uuid4()
    registry = ModelRegistry(gateway_engine)
    model = registry.create(
        administrator(scope, prepared.executor_id, scope.organization_id, "model.create"),
        model_input(transport.endpoint.endpoint_ref, tariff, prepared.executor_id),
        "SIMULATED-live-verification",
    )
    verifier = administrator(scope, prepared.executor_id, model.model_id, "model.verify")
    verification_id, profile = uuid4(), uuid4()
    required = frozenset({"endpoint", "identity", "usage"})
    pending = CapabilityVerificationResult.model_validate(
        {
            "environment_id": str(scope.environment_id),
            "organization_id": str(scope.organization_id),
            "verification_id": str(verification_id),
            "resource_kind": "MODEL",
            "resource_id": str(model.model_id),
            "revision": "1",
            "profile_ref": str(profile),
            "run_id": str(scope.run_id),
            "call_ids": [],
            "status": "Pending",
            "checks": [
                {
                    "check_id": item,
                    "required": True,
                    "status": "Pending",
                    "checked_at": None,
                    "evidence_refs": [],
                    "reason_ref": None,
                    "error": None,
                }
                for item in sorted(required)
            ],
            "result_ref": None,
            "error": None,
        }
    )
    in_progress = registry.record_verification(verifier, pending, required)
    assert in_progress.verification_state.value == "Pending"
    enable = administrator(scope, prepared.executor_id, model.model_id, "model.enable")
    enable_request = CapabilityEnableInput(
        revision="1",
        verification_ref=verification_id,
        scope_ref=uuid4(),
        policy_ref=uuid4(),
        reason="SIMULATED明确启用依据",
    )
    with pytest.raises(ValueError, match="尚未通过"):
        registry.enable(
            enable, model.model_id, enable_request, in_progress.version, "SIMULATED-too-early"
        )
    bindings = ModelBindings(registry, RuntimeQueue(gateway_engine))
    with engine.connect() as connection:
        manifest = connection.execute(
            text("SELECT manifest_id FROM runtime.run WHERE run_id=:run"),
            {"run": scope.run_id},
        ).scalar_one()
    selection = ModelSelection(
        manifest_id=manifest,
        node_key="simulation-node",
        capability="LLM",
        model_id=model.model_id,
        revision="1",
    )
    with gateway_engine.begin() as connection:
        candidate = bindings.verification_candidate(connection, lease, selection)
    definition = candidate.definition
    credential_version = SecretVersion(
        credential_ref=definition.credential_ref,
        version_id=uuid4(),
        environment_id=scope.environment_id,
        consumer_ids=frozenset({prepared.executor_id}),
        purpose=transport.endpoint.credential_purpose,
        valid_from=datetime.now(UTC) - timedelta(minutes=1),
        valid_until=datetime.now(UTC) + timedelta(hours=1),
        revoked_at=None,
        value=source.credential,
    )
    credential = SimulatedSecretProvider(prepared.executor_id, (credential_version,)).resolve(
        definition.credential_ref, scope.environment_id, transport.endpoint.credential_purpose
    )
    configuration = ModelCallConfiguration(
        model_id=model.model_id,
        model_revision=selection.revision,
        model_version=definition.model_version,
        configuration_ref=candidate.configuration_ref,
        pricing_version=definition.pricing_version,
        provider=definition.provider,
        endpoint_ref=definition.endpoint_ref,
        region=definition.region,
        credential_ref=definition.credential_ref,
        credential_version=credential.version_id,
    )
    call = prepared.model_copy(
        update={
            "model_id": model.model_id,
            "model_version": model.definition.model_version,
            "pricing_version": tariff,
            "native_unit": "request",
            "configuration": configuration.model_dump(mode="json"),
        }
    )
    with engine.begin() as connection:
        meter.register_price(
            connection,
            scope,
            PriceDefinition(
                pricing_version=tariff,
                currency="CNY",
                source_ref=uuid4(),
                source_version="SIMULATED-1",
                usage_mapping_ref=model.definition.usage_mapping_ref,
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
        meter.prepare(connection, scope, call)
        meter.begin_send(connection, scope, call.call_id)
    invocation = ProviderInvocation(
        call_id=call.call_id,
        model_version=call.model_version,
        capability="LLM",
        input={"text": "SIMULATED实际验证"},
        max_output_units=100,
        trace_id=call.trace_id.hex,
        span_id=call.span_id.hex[:16],
        initiator_id=prepared.executor_id,
        executor_id=prepared.executor_id,
        run_id=scope.run_id,
        step_id=prepared.step_id,
    )
    reply = transport.invoke(invocation, credential.value)
    assert source.requests == [invocation]
    assert reply.status == "Completed"
    assert reply.provider_request_id is not None
    assert reply.model_version == definition.model_version
    with engine.begin() as connection:
        response_ref = registry.record_response(
            connection, scope.environment_id, scope.organization_id, reply
        )
        metered = meter.apply_evidence(
            connection,
            scope,
            call.call_id,
            UsageEvidence(
                source_key=reply.source_key,
                kind="USAGE",
                evidence_ref=response_ref,
                actor_id=prepared.executor_id,
                reason="SIMULATED实际模型验证回执",
                provider_request_id=reply.provider_request_id,
                send_state="Sent",
                usage_state="Known",
                native_usage=reply.native_usage,
                input_units=None,
                output_units=None,
                actual_amount=None,
                currency="CNY",
                raw_usage=reply.raw_usage,
                settlement_amount=None,
            ),
            0,
        )
    assert metered["actual_amount"] == Decimal("1")
    assert metered["usage_state"] == "Known"
    result_ref = uuid4()
    finished = CapabilityVerificationResult.model_validate(
        {
            **pending.model_dump(mode="json"),
            "call_ids": [str(call.call_id)],
            "status": "Passed",
            "result_ref": str(result_ref),
            "checks": [
                {
                    "check_id": item,
                    "required": True,
                    "status": "Passed",
                    "checked_at": datetime.now(UTC).isoformat(),
                    "evidence_refs": [str(response_ref)],
                    "reason_ref": None,
                    "error": None,
                }
                for item in sorted(required)
            ],
        }
    )
    root = Path(__file__).parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    results = ResultStore(
        SchemaRegistry(documents[0], documents[1:]), {VERIFICATION_RESULT_SCHEMA: "1.0.0"}
    )
    with engine.begin() as connection:
        results.save(
            connection,
            scope,
            result_ref=result_ref,
            resource_type="step_output",
            object_id=lease.step_id,
            version=1,
            schema_id=VERIFICATION_RESULT_SCHEMA,
            schema_version="1.0.0",
            content=finished.model_dump(mode="json"),
        )
    verified = registry.record_verification(verifier, finished, required)
    assert verified.status.value == "Verified"
    repeated = registry.record_verification(verifier, finished, required)
    assert repeated.version == verified.version
    enabled = registry.enable(
        enable, model.model_id, enable_request, verified.version, "SIMULATED-enable"
    )
    assert enabled.status.value == "Enabled" and enabled.active_configuration is not None
    original = enabled.active_configuration
    with gateway_engine.connect() as connection:
        transaction = connection.begin()
        bindings.bind(connection, lease, selection)
        transaction.rollback()
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM model_gateway.run_binding WHERE run_id=:run"),
                {"run": scope.run_id},
            )
            == 0
        )
    with gateway_engine.begin() as connection:
        bound = bindings.bind(connection, lease, selection)
    assert bound.definition == original.definition
    assert bound.model_id == model.model_id and bound.revision == "1"
    assert bound.manifest_id == manifest and bound.node_key == "simulation-node"

    def bind_again(_: int) -> object:
        with gateway_engine.begin() as connection:
            return bindings.bind(connection, lease, selection)

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(bind_again, range(4))) == [bound] * 4
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM model_gateway.run_binding WHERE run_id=:run"),
                {"run": scope.run_id},
            )
            == 1
        )
    with pytest.raises(ValueError, match="事务"):
        with gateway_engine.connect() as connection:
            bindings.bind(connection, lease, selection)
    for changes in (
        {"manifest_id": uuid4()},
        {"node_key": "SIMULATED-other-node"},
        {"capability": "Vision"},
        {"revision": "2"},
        {"model_id": uuid4()},
    ):
        with pytest.raises(ValueError):
            with gateway_engine.begin() as connection:
                bindings.bind(
                    connection,
                    lease,
                    ModelSelection.model_validate(
                        {
                            **selection.model_dump(),
                            **changes,
                        }
                    ),
                )
    with pytest.raises(ValueError, match="资格"):
        with gateway_engine.begin() as connection:
            bindings.bind(
                connection, lease.model_copy(update={"fence": lease.fence + 1}), selection
            )
    other_leases: list[JobLease] = []
    for _ in range(2):
        run_id, step_id, job_id = uuid4(), uuid4(), uuid4()
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO runtime.run(environment_id,organization_id,run_id,initiator_id,"
                    "executor_id,application_id,manifest_id,client_key,request_hash,status,"
                    "deadline_at) "
                    "SELECT environment_id,organization_id,:new_run,initiator_id,executor_id,"
                    "application_id,manifest_id,:key,request_hash,'Running',deadline_at "
                    "FROM runtime.run WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id"
                ),
                {**scope.parameters(), "new_run": run_id, "key": str(uuid4())},
            )
            connection.execute(
                text(
                    "INSERT INTO runtime.step(environment_id,organization_id,run_id,step_id,"
                    "node_key,activation_no,status) VALUES(:environment_id,:organization_id,"
                    ":new_run,:step,'simulation-node',0,'Ready')"
                ),
                {**scope.parameters(), "new_run": run_id, "step": step_id},
            )
            connection.execute(
                text(
                    "INSERT INTO runtime.job(environment_id,organization_id,run_id,step_id,"
                    "job_id,queue,available_at,status) VALUES(:environment_id,:organization_id,"
                    ":new_run,:step,:job,'simulation-compute',statement_timestamp(),'Ready')"
                ),
                {**scope.parameters(), "new_run": run_id, "step": step_id, "job": job_id},
            )
        other = RuntimeQueue(engine).claim(
            scope.environment_id,
            scope.organization_id,
            "simulation-compute",
            uuid4(),
            600,
            run_id=run_id,
        )
        assert other is not None
        other_leases.append(other)
    with gateway_engine.begin() as connection:
        bindings.bind(connection, other_leases[0], selection)
    updated = registry.patch(
        administrator(scope, prepared.executor_id, model.model_id, "model.update"),
        model.model_id,
        ModelPatchInput(
            definition=model.definition.model_copy(update={"model_version": "SIMULATED-v2"})
        ),
        enabled.version,
        "SIMULATED-new-revision",
    )
    assert updated.revision == "2" and updated.active_configuration == original
    assert updated.definition.model_version == "SIMULATED-v2"
    with gateway_engine.begin() as connection:
        assert bindings.bind(connection, lease, selection) == bound
    exiting = registry.disable(
        administrator(scope, prepared.executor_id, model.model_id, "model.disable"),
        model.model_id,
        ModelDisableInput.model_validate(
            {
                "revision": "2",
                "mode": "NORMAL_EXIT",
                "scope_ref": str(uuid4()),
                "policy_ref": str(uuid4()),
                "impact_snapshot_ref": str(uuid4()),
                "effective_at": (datetime.now(UTC) + timedelta(seconds=5)).isoformat(),
                "existing_run_set_ref": str(uuid4()),
                "continuation_policy_ref": str(uuid4()),
                "owner_id": str(prepared.executor_id),
                "reason": "SIMULATED正常退出",
            }
        ),
        updated.version,
        "SIMULATED-exit",
        (scope.run_id,),
    )
    assert exiting.status.value == "Retiring" and exiting.exit_plan is not None
    with gateway_engine.begin() as connection:
        assert bindings.bind(connection, lease, selection) == bound
    with pytest.raises(ValueError, match="退出清单"):
        with gateway_engine.begin() as connection:
            bindings.bind(connection, other_leases[0], selection)
    with pytest.raises(ValueError, match="禁止新增"):
        with gateway_engine.begin() as connection:
            bindings.bind(connection, other_leases[1], selection)
    time.sleep(max(0.0, (exiting.exit_plan.effective_at - datetime.now(UTC)).total_seconds()))
    with pytest.raises(ValueError, match="退出"):
        with gateway_engine.begin() as connection:
            bindings.bind(connection, lease, selection)
    disabled = registry.disable(
        administrator(scope, prepared.executor_id, model.model_id, "model.disable"),
        model.model_id,
        ModelDisableInput.model_validate(
            {
                "revision": "2",
                "mode": "EMERGENCY",
                "scope_ref": str(uuid4()),
                "policy_ref": str(uuid4()),
                "impact_snapshot_ref": str(uuid4()),
                "effective_at": None,
                "existing_run_set_ref": None,
                "continuation_policy_ref": None,
                "owner_id": str(prepared.executor_id),
                "reason": "SIMULATED紧急停用",
            }
        ),
        exiting.version,
        "SIMULATED-emergency",
        (),
    )
    assert disabled.status.value == "Disabled" and disabled.active_configuration == original
    with pytest.raises(ValueError, match="停用"):
        with gateway_engine.begin() as connection:
            bindings.bind(connection, lease, selection)
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM model_gateway.run_binding WHERE run_id=:run"),
                {"run": scope.run_id},
            )
            == 1
        )

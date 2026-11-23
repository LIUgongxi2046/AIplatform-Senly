import json
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx2 as httpx
import psycopg.errors
import pytest
from senly.assets.errors import AssetFailure
from senly.assets.revisions import AssetService
from senly.contracts.catalog_models import (
    AssetContentInput,
    AssetRevisionCreateInput,
    AssetRevisionPublishInput,
    AssetValidationInput,
    CatalogReviewInput,
    CatalogSubmitInput,
)
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import TrustedExecutionContext
from senly.metering.models import PriceDefinition, PriceRate, UsageEvidence
from senly.model_gateway.provider import ProviderInvocation, ProviderTransport
from senly.model_gateway.registry import ModelRegistry
from senly.runtime.results import set_scope
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError
from test_metering_store import accounting_scenario
from test_model_registry import administrator
from test_provider import SimulatedProvider


def test_asset_read_and_sending_share_transaction(
    engine: Engine,
    gateway_engine: Engine,
    provider_server: tuple[ProviderTransport, SimulatedProvider],
) -> None:
    meter, scope, _, prepared, _, _ = accounting_scenario(engine)
    transport, source = provider_server
    price_id = uuid4()
    prepared = prepared.model_copy(update={"pricing_version": price_id, "native_unit": "request"})
    with gateway_engine.begin() as connection:
        meter.register_price(
            connection,
            scope,
            PriceDefinition(
                pricing_version=price_id,
                currency="CNY",
                source_ref=uuid4(),
                source_version="SIMULATED-price-1",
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
    root = Path(__file__).resolve().parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    catalog = next(item for item in documents if item.get("$id") == "urn:senly:lld:catalog:1.0.0")
    schemas = SchemaRegistry(catalog, [item for item in documents if item is not catalog])
    writer_engine = create_engine(
        engine.url.set(username="senly_fr31_assets"), hide_parameters=True
    )

    def authority(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
    ) -> TrustedExecutionContext:
        if not connection.in_transaction():
            raise ValueError("资产授权需要当前事务")
        return context.model_copy(update={"resource_id": resource, "action": action})

    writer = AssetService(writer_engine, schemas, authority)
    reader = AssetService(gateway_engine, schemas, authority)
    actor = prepared.executor_id
    create_content = administrator(scope, actor, scope.organization_id, "asset_content.create")
    content = writer.register_content(
        create_content,
        AssetContentInput(
            kind="SEPARATION_POLICY",
            schema_version="1.0.0",
            content={
                "kind": "SEPARATION_POLICY",
                "name": "SIMULATED事务锁验证",
                "owner_id": str(actor),
                "scope_ref": str(scope.organization_id),
                "source_policy_ref": str(uuid4()),
                "rules": [],
            },
        ),
        str(uuid4()),
    )
    revision = writer.create(
        administrator(scope, actor, scope.organization_id, "asset_revision.create"),
        AssetRevisionCreateInput(
            asset_id=None,
            revision="1",
            kind="SEPARATION_POLICY",
            schema_version="1.0.0",
            content_ref=content.content_id,
        ),
        str(uuid4()),
    )
    revision_id = revision.asset_revision_id
    check = writer.validate(
        administrator(scope, actor, revision_id, "asset_revision.validate"),
        revision_id,
        AssetValidationInput(revision="1", dependency_versions=[]),
        "1",
        str(uuid4()),
    )
    writer.transition(
        administrator(scope, actor, revision_id, "asset_revision.submit"),
        revision_id,
        CatalogSubmitInput.model_validate(
            {
                "revision": "1",
                "reason": "SIMULATED提交",
                "evaluation_ref": check.validation_id,
                "dependency_versions": [],
            }
        ),
        "2",
        str(uuid4()),
    )
    review = writer.transition(
        administrator(scope, actor, revision_id, "asset_revision.review"),
        revision_id,
        CatalogReviewInput.model_validate(
            {
                "revision": "1",
                "reason": "SIMULATED审核",
                "evaluation_ref": check.validation_id,
                "decision": "APPROVE",
                "evidence_refs": ["SIMULATED审核依据"],
            }
        ),
        "3",
        str(uuid4()),
    )
    writer.transition(
        administrator(scope, actor, revision_id, "asset_revision.publish"),
        revision_id,
        AssetRevisionPublishInput.model_validate(
            {
                "revision": "1",
                "reason": "SIMULATED发布",
                "review_ref": review.review_ref,
                "evaluation_ref": check.validation_id,
                "dependency_versions": [],
            }
        ),
        "4",
        str(uuid4()),
    )
    with gateway_engine.begin() as connection:
        meter.prepare(connection, scope, prepared)
    read_context = administrator(scope, actor, revision_id, "asset_revision.read")
    with pytest.raises(AssetFailure, match="类别"):
        with gateway_engine.begin() as connection:
            set_scope(connection, scope)
            reader.read_published_in_transaction(
                connection, read_context, revision_id, "PERMISSION_SET"
            )
            meter.begin_send(connection, scope, prepared.call_id)
    with gateway_engine.begin() as connection:
        assert meter.call(connection, scope, prepared.call_id)["send_state"] == "Prepared"
    with gateway_engine.begin() as connection:
        set_scope(connection, scope)
        result = reader.read_published_in_transaction(
            connection, read_context, revision_id, "SEPARATION_POLICY"
        )
        assert result.content.checksum == content.checksum
        sending = meter.begin_send(connection, scope, prepared.call_id)
        assert sending["send_state"] == "Sending"
        with pytest.raises(DBAPIError) as blocked, writer_engine.begin() as other:
            set_scope(other, scope)
            other.execute(text("SET LOCAL lock_timeout='250ms'"))
            other.execute(
                text("UPDATE assets.revision SET version=version+1 WHERE asset_revision_id=:id"),
                {"id": revision_id},
            )
        assert isinstance(blocked.value.orig, psycopg.errors.LockNotAvailable)
    with gateway_engine.begin() as connection:
        assert meter.call(connection, scope, prepared.call_id)["send_state"] == "Sending"
    invocation = ProviderInvocation(
        call_id=prepared.call_id,
        model_version=prepared.model_version,
        capability="LLM",
        input={"text": "SIMULATED已准入调用"},
        max_output_units=100,
        trace_id=prepared.trace_id.hex,
        span_id=prepared.span_id.hex[:16],
        initiator_id=actor,
        executor_id=actor,
        run_id=scope.run_id,
        step_id=prepared.step_id,
    )
    reply = transport.invoke(invocation, source.credential)
    assert source.requests == [invocation]
    with gateway_engine.begin() as connection:
        response_ref = ModelRegistry(gateway_engine).record_response(
            connection, scope.environment_id, scope.organization_id, reply
        )
        settled = meter.apply_evidence(
            connection,
            scope,
            prepared.call_id,
            UsageEvidence(
                source_key=reply.source_key,
                kind="USAGE",
                evidence_ref=response_ref,
                actor_id=actor,
                reason="SIMULATED原生回执",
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
        assert settled["send_state"] == "Sent"
        assert settled["usage_state"] == "Known" and settled["actual_amount"] == Decimal("1")
    with pytest.raises(DBAPIError) as immutable, gateway_engine.begin() as connection:
        set_scope(connection, scope)
        connection.execute(
            text("UPDATE assets.revision SET asset_revision_id=:asset WHERE asset_revision_id=:id"),
            {"asset": uuid4(), "id": revision_id},
        )
    assert isinstance(immutable.value.orig, psycopg.errors.RaiseException)
    with pytest.raises(DBAPIError) as denied, gateway_engine.begin() as connection:
        set_scope(connection, scope)
        connection.execute(
            text("UPDATE assets.revision SET version=version+1 WHERE asset_revision_id=:id"),
            {"id": revision_id},
        )
    assert isinstance(denied.value.orig, psycopg.errors.InsufficientPrivilege)
    writer_engine.dispose()


def test_failed_provider_response_keeps_original_reservation_and_prevents_resend(
    engine: Engine,
    gateway_engine: Engine,
    provider_server: tuple[ProviderTransport, SimulatedProvider],
) -> None:
    meter, scope, _, prepared, _, _ = accounting_scenario(engine)
    transport, source = provider_server
    source.fail_after_accept = True
    price_id = uuid4()
    prepared = prepared.model_copy(update={"pricing_version": price_id, "native_unit": "request"})
    with gateway_engine.begin() as connection:
        meter.register_price(
            connection,
            scope,
            PriceDefinition(
                pricing_version=price_id,
                currency="CNY",
                source_ref=uuid4(),
                source_version="SIMULATED-price-1",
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
        meter.prepare(connection, scope, prepared)
        sending = meter.begin_send(connection, scope, prepared.call_id)
        version = sending["version"]
    invocation = ProviderInvocation(
        call_id=prepared.call_id,
        model_version=prepared.model_version,
        capability="LLM",
        input={"text": "SIMULATED发送结果待核查"},
        max_output_units=100,
        trace_id=prepared.trace_id.hex,
        span_id=prepared.span_id.hex[:16],
        initiator_id=prepared.executor_id,
        executor_id=prepared.executor_id,
        run_id=scope.run_id,
        step_id=prepared.step_id,
    )
    with pytest.raises(httpx.HTTPStatusError):
        transport.invoke(invocation, source.credential)
    assert source.requests == [invocation]
    with gateway_engine.begin() as connection:
        unknown = meter.mark_send_unknown(connection, scope, prepared.call_id, version)
        assert unknown["send_state"] == "SendUnknown"
        assert unknown["usage_state"] == "Unknown" and unknown["actual_amount"] is None
        reservations = (
            connection.execute(
                text(
                    "SELECT amount,status FROM metering.reservation "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND call_id=:call_id"
                ),
                {**scope.parameters(), "call_id": prepared.call_id},
            )
            .mappings()
            .all()
        )
        assert reservations
        assert all(row["status"] == "Open" for row in reservations)
        assert all(row["amount"] == prepared.reservation_amount for row in reservations)
    with pytest.raises(ValueError, match="只能查询原请求"), gateway_engine.begin() as connection:
        meter.begin_send(connection, scope, prepared.call_id)
    assert source.requests == [invocation]
    reply = transport.query_original(invocation, source.credential)
    assert source.query_count == 1 and source.requests == [invocation]
    with gateway_engine.begin() as connection:
        response_ref = ModelRegistry(gateway_engine).record_response(
            connection, scope.environment_id, scope.organization_id, reply
        )
        recovered = meter.apply_evidence(
            connection,
            scope,
            prepared.call_id,
            UsageEvidence(
                source_key=reply.source_key,
                kind="USAGE",
                evidence_ref=response_ref,
                actor_id=prepared.executor_id,
                reason="SIMULATED原请求回执查询",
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
        assert recovered["send_state"] == "Sent"
        assert recovered["usage_state"] == "Known" and recovered["actual_amount"] == Decimal("1")
        states = (
            connection.execute(
                text(
                    "SELECT status FROM metering.reservation "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND call_id=:call_id"
                ),
                {**scope.parameters(), "call_id": prepared.call_id},
            )
            .scalars()
            .all()
        )
        assert states and all(state == "Settled" for state in states)
    assert source.requests == [invocation]

import json
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import SecretStr
from senly.contracts.capability_models import (
    CapabilityVerificationResult,
    ModelCreateInput,
    ModelView,
)
from senly.contracts.core_models import Kind
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    ResourceGrant,
    ServiceOwnership,
    TrustedExecutionContext,
)
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.metering.models import (
    BudgetDefinition,
    CallPreparation,
    HistoricalAttribution,
    PriceDefinition,
    PriceRate,
)
from senly.metering.store import MeteringStore
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.verification_cancellation import VerificationCancellationReconciler
from senly.runtime.results import RunScope, set_scope
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from starlette.testclient import TestClient
from test_asset_revisions import grant_permissions

from tests.engineering.test_model_verification_assets import verification_contents
from tests.security.model_verification_assets import publish_verification_assets
from tests.security.test_request_identity import IdentityEnvironment


@pytest.mark.parametrize("sending,replaced", [(False, False), (True, False), (False, True)])
def test_published_assets_and_original_run_are_fixed(
    environment: IdentityEnvironment, asset_client: TestClient, sending: bool, replaced: bool
) -> None:
    owner = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    gateway = create_engine(owner.url.set(username="senly_fr07_gateway"), hide_parameters=True)
    record = environment.identity
    organization = record.memberships[0].organization_id
    actor = record.principal.principal_id
    grant_permissions(environment, organization, ("model.create",))
    authority = cast(IdentityService, cast(FastAPI, asset_client.app).state.identity_service)
    identity = authority.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
    )
    context = authority.authorize(
        identity,
        AccessRequest(
            environment_id=record.environment_id,
            organization_id=organization,
            resource_id=organization,
            action="model.create",
            purpose="SIMULATED-FR31",
        ),
    )
    profile, input_content = verification_contents(
        record.environment_id, organization, actor, "SIMULATED-FR31"
    )
    registry = ModelRegistry(gateway)
    model = registry.create(
        context,
        ModelCreateInput.model_validate(
            {
                "name": "SIMULATED核查模型",
                "owner_id": actor,
                "definition": profile["configuration"],
            }
        ),
        "SIMULATED-model-verification-execution",
    )
    run_id, step_id, job_id, manifest_id, budget_id = (uuid4() for _ in range(5))
    scope = RunScope(record.environment_id, organization, run_id)
    now = datetime.now(UTC)
    with owner.begin() as connection:
        set_scope(connection, scope)
        connection.execute(
            text(
                "INSERT INTO runtime.run(environment_id,organization_id,run_id,"
                "initiator_id,executor_id,"
                "application_id,manifest_id,client_key,request_hash,status,deadline_at) VALUES "
                "(:environment_id,:organization_id,:run_id,:actor,:actor,:application,:manifest,"
                "'SIMULATED-verification',:digest,'Running',:deadline)"
            ),
            {
                **scope.parameters(),
                "actor": actor,
                "application": uuid4(),
                "manifest": manifest_id,
                "digest": "a" * 64,
                "deadline": now + timedelta(hours=1),
            },
        )
        connection.execute(
            text(
                "INSERT INTO runtime.step(environment_id,organization_id,run_id,step_id,node_key,"
                "activation_no,status) VALUES (:environment_id,:organization_id,:run_id,:step,"
                "'SIMULATED-verification',0,'Ready')"
            ),
            {**scope.parameters(), "step": step_id},
        )
        connection.execute(
            text(
                "INSERT INTO runtime.job(environment_id,organization_id,run_id,step_id,job_id,"
                "queue,"
                "available_at,status) VALUES (:environment_id,:organization_id,:run_id,:step,:job,"
                "'simulation-compute',:now,'Ready')"
            ),
            {**scope.parameters(), "step": step_id, "job": job_id, "now": now},
        )
        MeteringStore().create_budget(
            connection,
            scope,
            BudgetDefinition(
                scope_id=budget_id,
                parent_scope_id=None,
                currency="CNY",
                limit_amount=Decimal("10"),
                confirmed_amount=Decimal(0),
                reserved_amount=Decimal(0),
                valid_from=now - timedelta(minutes=1),
                valid_until=now + timedelta(hours=1),
                approval_ref=uuid4(),
            ),
            actor,
            "SIMULATED核查预算",
        )
    profile["model_id"] = str(model.model_id)
    profile["budget_scope_id"] = str(budget_id)
    profile["scope_ref"] = str(organization)

    def build_profile(input_revision: Any, saved_input: Any) -> dict[str, Any]:
        return {
            **profile,
            "input_ref": str(input_revision.asset_revision_id),
            "input_checksum": saved_input.checksum,
        }

    published, content, published_input, saved_input = publish_verification_assets(
        asset_client,
        {"Authorization": "Bearer " + environment.token()},
        organization,
        lambda resource, actions: grant_permissions(environment, resource, actions),
        input_content,
        build_profile,
    )
    values = {
        **scope.parameters(),
        "verification_id": uuid4(),
        "step_id": step_id,
        "job_id": job_id,
        "model_id": model.model_id,
        "revision": 1,
        "manifest_id": manifest_id,
        "node_key": "SIMULATED-verification",
        "capability": profile["capability"],
        "profile_ref": published.asset_revision_id,
        "profile_version": int(published.revision),
        "profile_digest": content.checksum,
        "input_ref": published_input.asset_revision_id,
        "input_version": int(published_input.revision),
        "input_digest": saved_input.checksum,
        "scope_ref": organization,
        "budget_scope_id": budget_id,
        "initiator_id": actor,
        "policy_version": 1,
        "request_hash": "b" * 64,
        "created_at": now,
    }
    grant_permissions(environment, model.model_id, ("model.verify",))
    verify_context = authority.authorize(
        identity,
        AccessRequest(
            environment_id=record.environment_id,
            organization_id=organization,
            resource_id=model.model_id,
            action="model.verify",
            purpose="SIMULATED-FR31",
        ),
    )
    authority_values = {
        **values,
        "principal_id": actor,
        "scope_version": 1,
        "policy_version": int(verify_context.policy_version),
        "purpose": verify_context.purpose,
        "identity": identity.model_dump(mode="json"),
        "context": verify_context.model_dump(mode="json"),
        "authority_hash": "c" * 64,
    }
    authority_statement = text(
        "INSERT INTO model_gateway.verification_authority "
        "(environment_id,organization_id,verification_id,run_id,step_id,job_id,principal_id,"
        "model_id,revision,profile_ref,input_ref,scope_ref,budget_scope_id,scope_version,"
        "policy_version,purpose,schema_version,authenticated_identity,execution_context,"
        "request_hash,authority_hash) VALUES "
        "(:environment_id,:organization_id,:verification_id,:run_id,:step_id,:job_id,"
        ":principal_id,:model_id,:revision,:profile_ref,:input_ref,:scope_ref,:budget_scope_id,"
        ":scope_version,:policy_version,:purpose,'1.0.0',:identity,:context,:request_hash,"
        ":authority_hash)"
    ).bindparams(bindparam("identity", type_=JSONB), bindparam("context", type_=JSONB))
    for change, code in (
        ({"job_id": uuid4()}, "23503"),
        ({"model_id": uuid4()}, "23514"),
        ({"profile_ref": uuid4()}, "23503"),
        ({"purpose": "SIMULATED-other"}, "23514"),
    ):
        with pytest.raises(DBAPIError) as denied, gateway.begin() as connection:
            set_scope(connection, scope)
            connection.execute(authority_statement, {**authority_values, **change})
        assert cast(psycopg.Error, denied.value.orig).sqlstate == code
    with gateway.begin() as connection:
        set_scope(connection, scope)
        connection.execute(authority_statement, authority_values)
        assert (
            connection.scalar(text("SELECT count(*) FROM model_gateway.verification_authority"))
            == 1
        )
    with gateway.begin() as connection:
        set_scope(connection, RunScope(record.environment_id, uuid4(), run_id))
        assert (
            connection.scalar(text("SELECT count(*) FROM model_gateway.verification_authority"))
            == 0
        )
    with pytest.raises(DBAPIError), owner.begin() as connection:
        set_scope(connection, scope)
        connection.execute(text("DELETE FROM model_gateway.verification_authority"))
    statement = text(
        "INSERT INTO model_gateway.verification_execution "
        "(environment_id,organization_id,verification_id,run_id,step_id,job_id,model_id,revision,"
        "manifest_id,node_key,capability,profile_ref,profile_version,profile_digest,input_ref,"
        "input_version,input_digest,scope_ref,budget_scope_id,initiator_id,policy_version,"
        "request_hash,created_at) VALUES "
        "(:environment_id,:organization_id,:verification_id,:run_id,:step_id,:job_id,:model_id,"
        ":revision,:manifest_id,:node_key,:capability,:profile_ref,:profile_version,:profile_digest,"
        ":input_ref,:input_version,:input_digest,:scope_ref,:budget_scope_id,:initiator_id,"
        ":policy_version,:request_hash,:created_at)"
    )
    for change, code in (
        ({"node_key": "wrong"}, "23514"),
        ({"job_id": uuid4()}, "23503"),
        ({"manifest_id": uuid4()}, "23514"),
        ({"profile_digest": "0" * 64}, "23514"),
        ({"input_version": 2}, "23514"),
    ):
        with pytest.raises(DBAPIError) as denied, gateway.begin() as connection:
            set_scope(connection, scope)
            connection.execute(statement, {**values, **change, "verification_id": uuid4()})
        assert cast(psycopg.Error, denied.value.orig).sqlstate == code
    with gateway.begin() as connection:
        set_scope(connection, scope)
        connection.execute(statement, values)
        assert (
            connection.scalar(text("SELECT count(*) FROM model_gateway.verification_execution"))
            == 1
        )
    with gateway.begin() as connection:
        set_scope(connection, RunScope(record.environment_id, uuid4(), run_id))
        assert (
            connection.scalar(text("SELECT count(*) FROM model_gateway.verification_execution"))
            == 0
        )
    with pytest.raises(DBAPIError), owner.begin() as connection:
        set_scope(connection, scope)
        connection.execute(text("UPDATE model_gateway.verification_execution SET revision=2"))
    service_id = uuid4()
    service = record.model_copy(
        update={
            "subject": "SIMULATED-reconcile-" + str(service_id),
            "principal": record.principal.model_copy(
                update={"principal_id": service_id, "kind": Kind.SERVICE}
            ),
            "memberships": (),
            "grants": (
                ResourceGrant(
                    environment_id=record.environment_id,
                    organization_id=organization,
                    resource_id=model.model_id,
                    action="model.verification.reconcile",
                    purpose="SIMULATED-FR31",
                    grant_id=uuid4(),
                    valid_from=now - timedelta(minutes=1),
                    valid_until=now + timedelta(hours=1),
                    revoked_at=None,
                    approval_ref=uuid4(),
                ),
            ),
            "authentication_version": "1",
            "policy_version": "1",
            "service_ownership": ServiceOwnership(
                organization_id=organization,
                department_id=uuid4(),
                responsible_employee_id=actor,
                cost_center_id=uuid4(),
                budget_scope_id=budget_id,
                purpose="SIMULATED-FR31",
                valid_from=now - timedelta(minutes=1),
                valid_until=now + timedelta(hours=1),
                approval_ref=uuid4(),
            ),
            "delegations": (),
        }
    )
    environment.store.put_identity(service)
    verification = CapabilityVerificationResult.model_validate(
        {
            "environment_id": record.environment_id,
            "organization_id": organization,
            "verification_id": values["verification_id"],
            "resource_kind": "MODEL",
            "resource_id": model.model_id,
            "revision": model.revision,
            "profile_ref": published.asset_revision_id,
            "run_id": run_id,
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
            "result_ref": "SIMULATED-verification",
            "error": None,
        }
    )
    with gateway.begin() as connection:
        set_scope(connection, scope)
        connection.execute(
            text(
                "INSERT INTO model_gateway.verification(environment_id,organization_id,"
                "verification_id,model_id,revision,run_id,document,required_checks) "
                "VALUES(:environment_id,:organization_id,:verification_id,:model_id,:revision,"
                ":run_id,:document,ARRAY['endpoint'])"
            ).bindparams(bindparam("document", type_=JSONB)),
            {**values, "document": verification.model_dump(mode="json")},
        )
        registry.save_version(
            connection,
            ModelView.model_validate(
                {
                    **model.model_dump(mode="json"),
                    "version": "2",
                    "verification_state": "Pending",
                    "verification_ref": values["verification_id"],
                    "verification_revision": model.revision,
                    "updated_at": datetime.now(UTC),
                }
            ),
            model.version,
        )
    replacement_id = uuid4()
    if replaced:
        replacement_run = uuid4()
        replacement_scope = RunScope(record.environment_id, organization, replacement_run)
        with owner.begin() as connection:
            set_scope(connection, replacement_scope)
            connection.execute(
                text(
                    "INSERT INTO runtime.run(environment_id,organization_id,run_id,initiator_id,"
                    "executor_id,application_id,manifest_id,client_key,request_hash,status,"
                    "deadline_at) VALUES(:environment_id,:organization_id,:run_id,:actor,:actor,"
                    ":application,:manifest,:key,:digest,'Running',:deadline)"
                ),
                {
                    **replacement_scope.parameters(),
                    "actor": actor,
                    "application": uuid4(),
                    "manifest": uuid4(),
                    "key": "SIMULATED-new-" + str(uuid4()),
                    "digest": "e" * 64,
                    "deadline": now + timedelta(hours=1),
                },
            )
            connection.execute(
                text(
                    "INSERT INTO model_gateway.verification(environment_id,organization_id,"
                    "verification_id,model_id,revision,run_id,document,required_checks) "
                    "VALUES(:environment_id,:organization_id,:verification_id,:model_id,:revision,"
                    ":run_id,:document,ARRAY['endpoint'])"
                ).bindparams(bindparam("document", type_=JSONB)),
                {
                    **replacement_scope.parameters(),
                    "verification_id": replacement_id,
                    "model_id": model.model_id,
                    "revision": int(model.revision),
                    "document": verification.model_copy(
                        update={"verification_id": replacement_id, "run_id": replacement_run}
                    ).model_dump(mode="json"),
                },
            )
        with gateway.begin() as connection:
            set_scope(connection, scope)
            previous_model = registry.current(
                connection, record.environment_id, organization, model.model_id
            )
            registry.save_version(
                connection,
                ModelView.model_validate(
                    {
                        **previous_model.model_dump(mode="json"),
                        "version": "3",
                        "verification_ref": replacement_id,
                        "updated_at": datetime.now(UTC),
                    }
                ),
                previous_model.version,
            )
    reconcile = create_engine(owner.url.set(username="senly_fr07_reconcile"), hide_parameters=True)
    statement = text(
        "SELECT * FROM model_gateway.reconcile_cancelled_verification("
        ":environment_id,:organization_id,:run_id,:verification_id,:executor)"
    )
    parameters = {**values, "executor": service_id}
    with pytest.raises(DBAPIError), gateway.begin() as connection:
        set_scope(connection, scope)
        connection.execute(
            text(
                "UPDATE model_gateway.verification SET document=jsonb_set("
                "document,'{status}',to_jsonb('NOT_RUN'::text)) "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND verification_id=:verification_id"
            ),
            values,
        )
    with pytest.raises(DBAPIError), reconcile.begin() as connection:
        set_scope(connection, scope)
        connection.execute(statement, parameters)
    call_id = uuid4()
    if sending:
        metering = MeteringStore()
        price_id = uuid4()
        with owner.begin() as connection:
            metering.register_price(
                connection,
                scope,
                PriceDefinition(
                    pricing_version=price_id,
                    currency="CNY",
                    source_ref=uuid4(),
                    source_version="SIMULATED-pricing",
                    usage_mapping_ref=uuid4(),
                    rates=(
                        PriceRate(
                            source_field="input_tokens",
                            native_unit="token",
                            unit_amount=Decimal("1"),
                            unit_quantity=Decimal("1"),
                        ),
                    ),
                    rounding="ROUND_HALF_EVEN",
                ),
            )
            metering.bind_run(
                connection,
                scope,
                budget_id,
                HistoricalAttribution(
                    organization_snapshot_ref=uuid4(),
                    initiator_id=actor,
                    principal_kind="EMPLOYEE",
                    membership_id=None,
                    position_id=None,
                    department_id=None,
                    responsible_employee_id=None,
                    cost_center_id=None,
                    source_ref=uuid4(),
                    source_version="SIMULATED-identity",
                    captured_at=now,
                ),
            )
            metering.prepare(
                connection,
                scope,
                CallPreparation(
                    call_id=call_id,
                    run_id=run_id,
                    step_id=step_id,
                    invocation_key="SIMULATED-cancellation",
                    request_hash="d" * 64,
                    original_call_id=None,
                    executor_id=actor,
                    model_id=model.model_id,
                    model_revision=1,
                    model_version="1",
                    pricing_version=price_id,
                    trace_id=uuid4(),
                    span_id=uuid4(),
                    configuration={"mode": "SIMULATED"},
                    native_unit="token",
                    currency="CNY",
                    reservation_amount=Decimal("1"),
                ),
            )
            metering.begin_send(connection, scope, call_id)
    with owner.begin() as connection:
        set_scope(connection, scope)
        connection.execute(
            text(
                "UPDATE runtime.run SET status='Cancelled',finished_at=now() "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND run_id=:run_id"
            ),
            scope.parameters(),
        )
    original_employee = environment.store.read_principal(record.environment_id, actor)
    assert original_employee is not None
    environment.store.put_identity(
        original_employee.model_copy(
            update={
                "grants": tuple(
                    grant for grant in original_employee.grants if grant.action != "model.verify"
                ),
                "policy_version": str(int(original_employee.policy_version) + 1),
            }
        )
    )
    authenticated_service = authority.authenticate_service_token(
        SecretStr(environment.token(sub=service.subject))
    )
    service_context = authority.authorize(
        authenticated_service,
        AccessRequest(
            environment_id=record.environment_id,
            organization_id=organization,
            resource_id=model.model_id,
            action="model.verification.reconcile",
            purpose="SIMULATED-FR31",
        ),
    )
    schema_root = Path(__file__).resolve().parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in schema_root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    governance = next(
        item for item in documents if item.get("$id") == "urn:senly:lld:governance:1.0.0"
    )
    schemas = SchemaRegistry(governance, [item for item in documents if item is not governance])

    assert isinstance(environment.store, PostgresIdentityStore)

    def authorize_service(
        connection: Connection, current: TrustedExecutionContext, target: UUID, action: str
    ) -> None:
        require_current_authorization(
            connection,
            environment.store,
            authority,
            current,
            target,
            action,
            restricted_locks=True,
            authenticated_identity=authenticated_service,
        )

    reconciler = VerificationCancellationReconciler(
        reconcile, ModelRegistry(reconcile, audit=AuditStore(schemas)), authorize_service
    )
    reconciled = reconciler.reconcile(service_context, run_id, values["verification_id"])
    assert reconciled.status.value == ("Unknown" if sending else "NOT_RUN")
    with reconcile.begin() as connection:
        set_scope(connection, scope)
        assert not connection.scalar(
            text("SELECT has_table_privilege(current_user,'model_gateway.verification','UPDATE')")
        )
        assert not connection.scalar(
            text("SELECT has_table_privilege(current_user,'model_gateway.model_resource','UPDATE')")
        )
        result = connection.execute(statement, parameters).one()
        expected_state = "Unknown" if sending else "NOT_RUN"
        assert result.result_document["status"] == expected_state
        assert result.result_document["checks"][0]["status"] == (
            "Pending" if sending else "NOT_RUN"
        )
        assert result.result_document["call_ids"] == ([str(call_id)] if sending else [])
        assert CapabilityVerificationResult.model_validate(result.result_document).run_id == run_id
        assert result.model_document is None
        repeated = connection.execute(statement, parameters).one()
        assert (
            repeated.result_document == result.result_document and repeated.model_document is None
        )
    with owner.begin() as connection:
        set_scope(connection, scope)
        model_document = connection.scalar(
            text(
                "SELECT document FROM model_gateway.directory_version WHERE "
                "environment_id=:environment_id AND organization_id=:organization_id "
                "AND model_id=:model_id AND version=3"
            ),
            values,
        )
        if replaced:
            assert model_document["verification_ref"] == str(replacement_id)
            assert model_document["verification_state"] == "Pending"
        else:
            assert model_document["verification_state"] == expected_state
            assert model_document["version"] == "3"
            assert ModelView.model_validate(model_document).model_id == model.model_id
    with reconcile.begin() as connection:
        set_scope(connection, RunScope(record.environment_id, uuid4(), run_id))
        with pytest.raises(DBAPIError):
            connection.execute(statement, parameters)
    review_id = uuid4()
    review_values = {
        **values,
        "review_id": review_id,
        "actor_id": actor,
        "decision": "CONFIRM",
        "reason": "SIMULATED人工复核",
        "confirmed": True,
        "model_version": 3,
        "request_hash": "f" * 64,
    }
    review_statement = text(
        "INSERT INTO model_gateway.verification_review(environment_id,organization_id,review_id,"
        "model_id,verification_id,run_id,actor_id,revision,decision,reason,confirmed,created_at,"
        "model_version,request_hash) VALUES(:environment_id,:organization_id,:review_id,:model_id,"
        ":verification_id,:run_id,:actor_id,:revision,:decision,:reason,:confirmed,:created_at,"
        ":model_version,:request_hash)"
    )
    with pytest.raises(DBAPIError), gateway.begin() as connection:
        set_scope(connection, scope)
        connection.execute(review_statement, {**review_values, "confirmed": False})
    with pytest.raises(DBAPIError), gateway.begin() as connection:
        set_scope(connection, scope)
        connection.execute(review_statement, {**review_values, "run_id": uuid4()})
    with gateway.begin() as connection:
        set_scope(connection, scope)
        connection.execute(review_statement, review_values)
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM model_gateway.verification_review WHERE review_id=:review"
                ),
                {"review": review_id},
            )
            == 1
        )
    with pytest.raises(DBAPIError), owner.begin() as connection:
        set_scope(connection, scope)
        connection.execute(
            text(
                "UPDATE model_gateway.verification_review SET decision='RETURN' WHERE review_id=:review"
            ),
            {"review": review_id},
        )
    current_service = environment.store.read_principal(record.environment_id, service_id)
    assert current_service is not None
    environment.store.put_identity(
        current_service.model_copy(
            update={
                "grants": (),
                "policy_version": str(int(current_service.policy_version) + 1),
            }
        )
    )
    with pytest.raises(IdentityFailure):
        reconciler.reconcile(service_context, run_id, values["verification_id"])
    reconcile.dispose()
    owner.dispose()
    gateway.dispose()

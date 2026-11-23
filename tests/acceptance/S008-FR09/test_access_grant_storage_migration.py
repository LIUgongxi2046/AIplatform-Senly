import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from senly.contracts.capability_models import AccessGrantView
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.errors import IdentityFailure
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.tooling.access_grant_store import AccessGrantStore
from senly.tooling.service import seed_reference_data
from sqlalchemy import MetaData, Table, create_engine, insert, select, text, update
from sqlalchemy.exc import DBAPIError


def test_access_grant_scope_versions_and_atomic_events() -> None:
    engine = create_engine(os.environ["SENLY_FR09_DATABASE_URL"], hide_parameters=True)
    environment, organization, actor, grant_id = (uuid4() for _ in range(4))
    initiator = uuid4()
    now = datetime.now(UTC)
    root = Path(__file__).resolve().parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    governance = next(
        item for item in documents if item.get("$id") == "urn:senly:lld:governance:1.0.0"
    )
    schemas = SchemaRegistry(governance, [item for item in documents if item is not governance])
    policy = RetentionPolicy(
        environment_id=environment,
        organization_id=organization,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-FR09-policy",
        valid_from=now - timedelta(days=1),
        valid_until=now + timedelta(days=1),
    )
    seed_reference_data(
        engine,
        environment,
        organization,
        actor_id=actor,
        audit=AuditStore(schemas),
        policies=SimulatedRetentionPolicySource((policy,)),
    )
    metadata = MetaData(schema="tooling")
    record = Table("access_grant_record", metadata, autoload_with=engine)
    revision = Table("access_grant_revision", metadata, autoload_with=engine)
    command = Table("access_grant_command", metadata, autoload_with=engine)
    receipt = Table("access_grant_consumer_receipt", metadata, autoload_with=engine)
    verification_request = Table(
        "access_grant_verification_request", metadata, autoload_with=engine
    )
    api = Table("api_registry", metadata, autoload_with=engine)
    scope = {"environment": str(environment), "organization": str(organization)}
    set_scope = text(
        "SELECT set_config('senly.environment_id',:environment,true),"
        "set_config('senly.organization_id',:organization,true)"
    )
    with engine.begin() as connection:
        connection.execute(set_scope, scope)
        target = connection.execute(
            select(api.c.resource_id, api.c.revision).where(
                api.c.environment_id == str(environment),
                api.c.organization_id == str(organization),
                api.c.api_id == "API-TOOL-METRICS",
            )
        ).one()
    boundary = {
        "resource_kind": "API",
        "resource_id": str(target.resource_id),
        "resource_revision": str(target.revision),
        "consumer": {"kind": "PROJECT", "consumer_id": str(uuid4())},
        "scope_ref": str(uuid4()),
        "actions": ["read"],
        "purpose": "SIMULATED-FR09",
        "budget_scope_id": None,
        "quota_policy_ref": str(uuid4()),
        "valid_from": now.isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(),
        "policy_ref": str(uuid4()),
        "replaces_grant_id": None,
        "reason": "模拟访问申请",
    }
    document = AccessGrantView.model_validate(
        {
            "environment_id": environment,
            "organization_id": organization,
            "grant_id": grant_id,
            "version": "1",
            "created_at": now,
            "created_by": actor,
            "updated_at": now,
            "definition": boundary,
            "requested_by": initiator,
            "requested_at": None,
            "request_ref": uuid4(),
            "status": "Draft",
            "enforcement_state": "DISABLED",
            "verification_state": "NOT_RUN",
            "verification_ref": None,
            "effective": False,
            "decision_ref": None,
            "decided_by": None,
            "decided_at": None,
            "approved_scope_ref": None,
            "approved_expires_at": None,
            "policy_version": None,
            "revocation_ref": None,
            "revoked_by": None,
            "revoked_at": None,
            "superseded_by": None,
        }
    ).model_dump(mode="json")
    row = {
        "environment_id": str(environment),
        "organization_id": str(organization),
        "grant_id": grant_id,
        "version": 1,
        "resource_kind": "API",
        "resource_id": target.resource_id,
        "api_resource_id": target.resource_id,
        "tool_resource_id": None,
        "resource_revision": target.revision,
        "consumer_kind": "PROJECT",
        "consumer_id": boundary["consumer"]["consumer_id"],
        "status": "Draft",
        "enforcement_state": "DISABLED",
        "verification_state": "NOT_RUN",
        "effective": False,
        "payload": document,
        "created_by": actor,
        "created_at": now,
        "updated_at": now,
    }
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(insert(record).values(**row))
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(insert(record).values(**{**row, "api_resource_id": None}))
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            other = str(uuid4())
            connection.execute(set_scope, {**scope, "organization": other})
            other_document = {**document, "organization_id": other}
            connection.execute(
                insert(record).values(
                    **{
                        **row,
                        "organization_id": other,
                        "payload": other_document,
                    }
                )
            )
    store = AccessGrantStore(engine)
    with engine.begin() as connection:
        connection.execute(set_scope, scope)
        store.append(
            connection,
            AccessGrantView.model_validate(document),
            actor,
            "created",
            "SIMULATED-create",
            "a" * 64,
            now,
            None,
        )
        assert store.previous(
            connection,
            environment,
            organization,
            actor,
            "created",
            "SIMULATED-create",
            "a" * 64,
        ) == AccessGrantView.model_validate(document)
        with pytest.raises(IdentityFailure) as conflict:
            store.previous(
                connection,
                environment,
                organization,
                actor,
                "created",
                "SIMULATED-create",
                "b" * 64,
            )
        assert conflict.value.status_code == 409
        assert conflict.value.code == "IDEMPOTENCY_CONFLICT"
    with engine.begin() as connection:
        connection.execute(set_scope, scope)
        assert (
            connection.scalar(select(record.c.payload).where(record.c.grant_id == grant_id))
            == document
        )
        assert store.previous(
            connection,
            environment,
            organization,
            actor,
            "created",
            "SIMULATED-create",
            "a" * 64,
        ) == AccessGrantView.model_validate(document)
        with pytest.raises(DBAPIError) as waiting, engine.begin() as contender:
            contender.execute(set_scope, scope)
            contender.execute(text("SET LOCAL lock_timeout = '200ms'"))
            store.previous(
                contender,
                environment,
                organization,
                actor,
                "created",
                "SIMULATED-create",
                "a" * 64,
            )
        assert getattr(waiting.value.orig, "sqlstate", None) == "55P03"
    next_document = {
        **document,
        "version": "2",
        "status": "Pending",
        "requested_at": now.isoformat(),
    }
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(
                update(record)
                .where(record.c.grant_id == grant_id)
                .values(
                    version=2,
                    status="Pending",
                    payload=next_document,
                )
            )
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(
                update(record)
                .where(record.c.grant_id == grant_id)
                .values(
                    version=2,
                    status="Pending",
                    payload=next_document,
                )
            )
            connection.execute(
                insert(revision).values(
                    environment_id=str(environment),
                    organization_id=str(organization),
                    grant_id=grant_id,
                    version=2,
                    payload=next_document,
                    actor_id=actor,
                    operation="request",
                    created_at=now,
                    event_id=uuid4(),
                )
            )
    with engine.begin() as connection:
        connection.execute(set_scope, scope)
        store.append(
            connection,
            AccessGrantView.model_validate(next_document),
            actor,
            "request",
            "SIMULATED-request",
            "a" * 64,
            now,
            "1",
        )
        assert store.read(connection, environment, organization, grant_id) == (
            AccessGrantView.model_validate(next_document)
        )
        assert store.list_current(
            connection,
            environment,
            organization,
            resource_id=target.resource_id,
            consumer_id=None,
            status="Pending",
            as_of=now,
            before=None,
            limit=10,
        ) == [AccessGrantView.model_validate(next_document)]
        assert (
            store.list_current(
                connection,
                environment,
                organization,
                resource_id=target.resource_id,
                consumer_id=None,
                status="Draft",
                as_of=now,
                before=None,
                limit=10,
            )
            == []
        )
        assert store.previous(
            connection,
            environment,
            organization,
            actor,
            "created",
            "SIMULATED-create",
            "a" * 64,
        ) == AccessGrantView.model_validate(document)
        with pytest.raises(ValueError, match="版本已经变化"):
            store.append(
                connection,
                AccessGrantView.model_validate(next_document),
                actor,
                "request",
                "SIMULATED-other",
                "b" * 64,
                now,
                "1",
            )
    with engine.begin() as connection:
        connection.execute(set_scope, scope)
        assert connection.scalar(select(record.c.version).where(record.c.grant_id == grant_id)) == 2
        assert (
            connection.scalar(
                select(revision.c.payload).where(
                    revision.c.grant_id == grant_id, revision.c.version == 1
                )
            )
            == document
        )
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(
                insert(command).values(
                    environment_id=str(environment),
                    organization_id=str(organization),
                    actor_id=actor,
                    operation="request",
                    idempotency_key="SIMULATED-request",
                    request_digest="a" * 64,
                    grant_id=grant_id,
                    result_version=2,
                    created_at=now,
                )
            )
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(
                update(record)
                .where(record.c.grant_id == grant_id)
                .values(
                    version=3,
                    status="Draft",
                    payload={**next_document, "version": "3", "status": "Draft"},
                )
            )
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(
                update(record)
                .where(record.c.grant_id == grant_id)
                .values(
                    version=3,
                    payload={**next_document, "version": "3", "requested_by": str(uuid4())},
                )
            )
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(
                insert(receipt).values(
                    environment_id=str(environment),
                    organization_id=str(organization),
                    grant_id=grant_id,
                    policy_version=1,
                    consumer_kind="PROJECT",
                    consumer_id=UUID(boundary["consumer"]["consumer_id"]),
                    receipt_version=1,
                    receipt_id=uuid4(),
                    operation="ENABLE",
                    state="Pending",
                    audit_event_id=uuid4(),
                    created_at=now,
                )
            )
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(
                insert(verification_request).values(
                    environment_id=str(environment),
                    organization_id=str(organization),
                    grant_id=grant_id,
                    request_version=2,
                    profile_ref=uuid4(),
                    scope_ref=UUID(boundary["scope_ref"]),
                    requested_by=actor,
                    requested_at=now,
                    runtime_environment_id=environment,
                    runtime_organization_id=organization,
                    run_id=uuid4(),
                    step_id=uuid4(),
                    job_id=uuid4(),
                )
            )
    with engine.begin() as connection:
        connection.execute(set_scope, {**scope, "organization": str(uuid4())})
        assert (
            connection.scalar(select(record.c.grant_id).where(record.c.grant_id == grant_id))
            is None
        )
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(update(revision).values(operation="changed"))
    administrator = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    with pytest.raises(DBAPIError):
        with administrator.begin() as connection:
            connection.execute(set_scope, scope)
            connection.execute(update(revision).values(operation="changed"))
    administrator.dispose()
    decision = Table("access_grant_decision", metadata, autoload_with=engine)
    decision_ref = uuid4()
    approved = AccessGrantView.model_validate(
        {
            **next_document,
            "version": "3",
            "status": "Approved",
            "decision_ref": decision_ref,
            "decided_by": actor,
            "decided_at": now,
            "approved_scope_ref": boundary["scope_ref"],
            "approved_expires_at": now + timedelta(minutes=30),
            "policy_version": "1",
        }
    )
    decision_values = {
        "environment_id": str(environment),
        "organization_id": str(organization),
        "decision_ref": decision_ref,
        "grant_id": grant_id,
        "result_version": 3,
        "decision": "APPROVE",
        "applicant_id": initiator,
        "decider_id": actor,
        "scope_ref": UUID(boundary["scope_ref"]),
        "approved_expires_at": now + timedelta(minutes=30),
        "role_id": UUID(boundary["policy_ref"]),
        "role_policy_version": 1,
        "permission_ref": uuid4(),
        "permission_revision": 1,
        "permission_digest": "d" * 64,
        "separation_ref": uuid4(),
        "separation_version": 1,
        "separation_digest": "e" * 64,
        "separation_rule_id": uuid4(),
        "reason": "SIMULATED审批",
        "evidence_refs": ["SIMULATED原审批依据"],
        "decided_at": now,
    }
    with pytest.raises(DBAPIError) as missing_decision, engine.begin() as connection:
        connection.execute(set_scope, scope)
        store.append(
            connection, approved, actor, "approve", "SIMULATED-approve", "c" * 64, now, "2"
        )
    assert getattr(missing_decision.value.orig, "sqlstate", None) == "23514"
    with pytest.raises(DBAPIError) as wrong_decider, engine.begin() as connection:
        connection.execute(set_scope, scope)
        store.append(
            connection, approved, actor, "approve", "SIMULATED-approve", "c" * 64, now, "2"
        )
        connection.execute(insert(decision).values(**{**decision_values, "decider_id": uuid4()}))
    assert getattr(wrong_decider.value.orig, "sqlstate", None) == "23514"
    with pytest.raises(DBAPIError) as missing_assets, engine.begin() as connection:
        connection.execute(set_scope, scope)
        store.append(
            connection, approved, actor, "approve", "SIMULATED-approve", "c" * 64, now, "2"
        )
        connection.execute(insert(decision).values(**decision_values))
    assert getattr(missing_assets.value.orig, "sqlstate", None) == "23503"
    with engine.begin() as connection:
        connection.execute(set_scope, scope)
        assert store.read(connection, environment, organization, grant_id) == (
            AccessGrantView.model_validate(next_document)
        )
        assert connection.scalar(select(decision.c.decision_ref)) is None
    engine.dispose()

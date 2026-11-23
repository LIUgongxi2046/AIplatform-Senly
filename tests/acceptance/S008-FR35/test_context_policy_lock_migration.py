from typing import Any, cast
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError


def test_current_policy_lock_serializes_save_and_consume(context: Any) -> None:
    response = context.client.post(
        "/api/v1/context/data-processing-policy",
        json={
            "processing_region": "SIMULATED区域",
            "provider": "SIMULATED提供方",
            "task_retention": "90天",
            "audit_retention": "365天",
            "personal_memory": "不保存",
            "export_permission": "授权人员",
            "effective_version": "SIMULATED-lock-policy-1",
            "frozen_retention": "按政策保留",
            "export_record": "记录授权",
            "region_policy_version": "SIMULATED-region-1",
        },
        headers=context.headers({"context.policy.write"}, key="SIMULATED-lock-policy-1"),
    )
    assert response.status_code == 200, response.text
    gateway = create_engine(
        context.engine.url.set(username="senly_fr07_gateway"), hide_parameters=True
    )
    scope = {
        "environment": str(context.environment_id),
        "organization": str(context.organization_id),
    }
    set_scope = text(
        "SELECT set_config('senly.environment_id',:environment,true),"
        "set_config('senly.organization_id',:organization,true)"
    )
    lock = text("SELECT context.lock_data_processing_policy(:environment,:organization,:shared)")
    with gateway.begin() as reading:
        reading.execute(set_scope, scope)
        reading.execute(lock, {**scope, "shared": True})
        row = reading.execute(
            text("SELECT policy_id,version FROM context.data_processing_policy_current")
        ).one()
        assert row.policy_id == response.json()["policy_id"]
        with pytest.raises(DBAPIError) as blocked, context.engine.begin() as writing:
            writing.execute(set_scope, scope)
            writing.execute(text("SET LOCAL lock_timeout='250ms'"))
            writing.execute(lock, {**scope, "shared": False})
        assert cast(psycopg.Error, blocked.value.orig).sqlstate == "55P03"
    with context.engine.begin() as writing:
        writing.execute(set_scope, scope)
        writing.execute(lock, {**scope, "shared": False})
        with pytest.raises(DBAPIError) as blocked, gateway.begin() as reading:
            reading.execute(set_scope, scope)
            reading.execute(text("SET LOCAL lock_timeout='250ms'"))
            reading.execute(lock, {**scope, "shared": True})
        assert cast(psycopg.Error, blocked.value.orig).sqlstate == "55P03"
    with pytest.raises(DBAPIError) as denied, gateway.begin() as connection:
        connection.execute(set_scope, scope)
        connection.execute(lock, {**scope, "organization": str(uuid4()), "shared": True})
    assert cast(psycopg.Error, denied.value.orig).sqlstate == "23514"
    with pytest.raises(DBAPIError) as denied, gateway.begin() as connection:
        connection.execute(set_scope, scope)
        connection.execute(
            text("UPDATE context.data_processing_policy_current SET version=version")
        )
    assert cast(psycopg.Error, denied.value.orig).sqlstate == "42501"
    with pytest.raises(DBAPIError), context.engine.begin() as connection:
        connection.execute(set_scope, scope)
        connection.execute(text("UPDATE context.data_processing_policy SET provider='changed'"))
    with pytest.raises(DBAPIError) as denied, context.engine.begin() as connection:
        connection.execute(set_scope, scope)
        connection.execute(
            text("UPDATE context.data_processing_policy_current SET policy_id=:unknown"),
            {"unknown": str(uuid4())},
        )
    assert cast(psycopg.Error, denied.value.orig).sqlstate == "23503"
    with gateway.begin() as connection:
        connection.execute(set_scope, {**scope, "organization": str(uuid4())})
        assert (
            connection.execute(
                text("SELECT policy_id FROM context.data_processing_policy_current")
            ).first()
            is None
        )
    gateway.dispose()

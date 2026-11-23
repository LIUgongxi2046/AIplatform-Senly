import os
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import psycopg.errors
import pytest
from senly.tooling import store
from sqlalchemy import Table, create_engine, select, text
from sqlalchemy.exc import IntegrityError


@pytest.mark.parametrize(
    ("table", "identifier"), [(store.tool, "tool_id"), (store.api_registry, "api_id")]
)
def test_resource_identity_is_persistent_scoped_and_immutable(
    table: Table, identifier: str
) -> None:
    engine = create_engine(os.environ["SENLY_TOOLING_DATABASE_URL"], hide_parameters=True)
    environment, organization = str(uuid4()), str(uuid4())
    now = datetime.now(UTC)
    original_key = "SIMULATED-identity-" + uuid4().hex
    values: dict[str, Any] = {
        "environment_id": environment,
        "organization_id": organization,
        identifier: original_key,
        "created_at": now,
        "created_by": str(uuid4()),
        "updated_at": now,
        "name": "SIMULATED资源关联检查",
        "category": "协作通知",
        "system_name": "SIMULATED",
        "owner_name": "SIMULATED负责人",
        "scope": "simulation.read",
    }
    if identifier == "tool_id":
        values.update(
            protocol="REST",
            operation="readSimulation",
            mode="Read",
            tool_version="v1",
            status="Draft",
            resource_scope="SIMULATED",
            credential_ref="SIMULATED-reference",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            policy={},
            verification_state="NotRun",
        )
    else:
        values.update(
            direction="Platform",
            project_name="SIMULATED项目",
            method="GET",
            path="/SIMULATED/" + uuid4().hex,
            operation_id="readSimulation",
            api_version="v1",
            stage="Draft",
            description="SIMULATED资源关联检查",
            api_environment="TEST",
        )
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": environment, "organization": organization},
        )
        resource_id = connection.scalar(
            table.insert().values(**values).returning(table.c.resource_id)
        )
        assert isinstance(resource_id, UUID)
        original = table.c[identifier] == original_key
        connection.execute(
            table.update().where(original).values(revision=2, name="SIMULATED新名称")
        )
        current = connection.execute(
            select(table.c.resource_id, table.c.revision).where(original)
        ).one()
        assert current == (resource_id, 2)
        for changed in (
            {"resource_id": uuid4()},
            {identifier: "SIMULATED-replaced-" + uuid4().hex},
            {"environment_id": str(uuid4())},
            {"organization_id": str(uuid4())},
        ):
            with pytest.raises(IntegrityError) as immutable, connection.begin_nested():
                connection.execute(table.update().where(original).values(**changed))
            assert isinstance(immutable.value.orig, psycopg.errors.CheckViolation)
        duplicate = {
            **values,
            identifier: "SIMULATED-copy-" + uuid4().hex,
            "resource_id": resource_id,
        }
        if identifier == "api_id":
            duplicate["path"] = "/SIMULATED/" + uuid4().hex
        with pytest.raises(IntegrityError) as repeated, connection.begin_nested():
            connection.execute(table.insert().values(**duplicate))
        assert isinstance(repeated.value.orig, psycopg.errors.UniqueViolation)
        assert repeated.value.orig.diag.constraint_name == table.name + "_resource_identity"
        assert connection.scalar(select(table.c.resource_id).where(original)) == resource_id
    engine.dispose()

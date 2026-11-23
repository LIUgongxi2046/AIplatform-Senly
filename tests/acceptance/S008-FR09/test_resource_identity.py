from typing import Any
from uuid import UUID

import pytest
from senly.contracts.capability_models import ToolingResourceIdentity
from senly.tooling import store
from sqlalchemy import select, text


@pytest.mark.parametrize(
    ("collection", "identifier", "kind", "table"),
    [
        ("tools", "TOOL-METRICS", "TOOL", store.tool),
        ("apis", "API-TOOL-METRICS", "API", store.api_registry),
    ],
)
def test_normal_resource_detail_preserves_persisted_identity(
    tooling: Any, collection: str, identifier: str, kind: str, table: Any
) -> None:
    headers = tooling.headers({"tool.read", "api.read"})
    path = f"/api/v1/tooling/{collection}/{identifier}"
    response = tooling.client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    identity = ToolingResourceIdentity.model_validate(response.json()["resource_identity"])
    assert identity.resource_kind.value == kind
    assert identity.environment_id == tooling.environment_id
    assert identity.organization_id == tooling.organization_id
    assert identity.resource_revision == response.json()["revision"]
    with tooling.engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(tooling.environment_id),
                "organization": str(tooling.organization_id),
            },
        )
        value = connection.scalar(
            select(table.c.resource_id).where(
                table.c.environment_id == str(tooling.environment_id),
                table.c.organization_id == str(tooling.organization_id),
                table.c.tool_id == identifier if kind == "TOOL" else table.c.api_id == identifier,
            )
        )
    assert UUID(str(value)) == identity.resource_id
    refreshed = tooling.client.get(path, headers=headers)
    assert refreshed.json()["resource_identity"] == response.json()["resource_identity"]

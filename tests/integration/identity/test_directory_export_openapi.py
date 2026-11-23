from pathlib import Path

from senly.contracts.resource_api import ResourceApi
from starlette.testclient import TestClient

from tests.integration.identity.test_management_directory import (
    directory_client as directory_client,
)
from tests.integration.identity.test_management_directory import (
    directory_environment as directory_environment,
)


def test_fr14_mounted_export_openapi_matches_resource_catalog(directory_client: TestClient) -> None:
    root = Path(__file__).resolve().parents[3]
    catalog = ResourceApi.model_validate_json(
        (root / "services/platform/openapi/identity.resources.json").read_bytes()
    )
    response = directory_client.get("/openapi.json")
    assert response.status_code == 200, response.text
    paths = response.json()["paths"]
    for resource in catalog.resources:
        commands = [item for item in resource.collection_commands if item.name == "export"]
        if not commands:
            continue
        reads = [item for item in resource.collection_reads if item.name == "export"]
        assert len(commands) == 1 and len(reads) == 1
        command, read = commands[0], reads[0]
        lookup = read.lookup_read()
        content = read.content_read()
        assert lookup is not None and content is not None
        base = f"/api/v1/{resource.name}/export"
        operations = (
            (
                paths[base]["post"],
                command.operation_identifier(resource.singular),
                command.permission,
            ),
            (paths[base]["get"], lookup[0], lookup[1]),
            (paths[base + "/{id}"]["get"], read.operation_id, read.permission),
            (paths[base + "/{id}/content"]["get"], content[0], content[1]),
        )
        for operation, operation_id, permission in operations:
            assert operation["operationId"] == operation_id
            assert operation["x-permission"] == permission
            assert operation["security"] == [{"session": []}, {"delegatedToken": []}]
        parameters = paths[base]["get"]["parameters"]
        query = [item for item in parameters if item["in"] == "query"]
        assert len(query) == 1
        assert query[0]["name"] == lookup[2].name and query[0]["required"] is True
        assert query[0]["schema"]["$ref"] == lookup[2].schema_ref
        actual_schema = paths[base + "/{id}/content"]["get"]["responses"]["200"]["content"]
        assert actual_schema["application/json"]["schema"]["$ref"] == content[2]

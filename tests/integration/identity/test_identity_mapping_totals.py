from datetime import UTC, datetime, timedelta
from uuid import uuid4

from senly.contracts.identity_models import IdentityMappingView
from starlette.testclient import TestClient

from tests.integration.identity.test_management_directory import (
    directory_client as directory_client,
)
from tests.integration.identity.test_management_directory import (
    directory_environment as directory_environment,
)
from tests.integration.identity.test_management_directory import grant_directory, persist_view
from tests.security.test_request_identity import IdentityEnvironment


def test_fr14_mapping_total_covers_all_visible_rows_and_filters(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    now = datetime.now(UTC)
    resource_ids = [uuid4() for _ in range(103)]
    source = {
        "source_system_id": str(uuid4()),
        "external_id": "SIMULATED-mapping-count",
        "source_version": "1",
        "source_record_ref": "urn:senly:simulation:mapping-count",
    }
    for index, resource_id in enumerate(resource_ids):
        created_at = now + timedelta(microseconds=index)
        view = IdentityMappingView.model_validate(
            {
                "environment_id": environment.identity.environment_id,
                "organization_id": environment.identity.memberships[0].organization_id,
                "resource_id": resource_id,
                "version": "1",
                "created_by": environment.identity.principal.principal_id,
                "created_at": created_at,
                "updated_at": created_at,
                "definition": {
                    "identity_provider_id": uuid4(),
                    "external_subject": f"SIMULATED-count-subject-{index}",
                    "employee_id": f"SIMULATED-count-{index}",
                    "display_name": "SIMULATED甲组" if index < 50 else "SIMULATED乙组",
                    "employment_state": "Active",
                    "memberships": [],
                    "allowed_client_ids": ["senly-web-simulation"],
                    "source": source,
                },
                "principal_id": environment.identity.principal.principal_id,
                "status": "Pending",
                "authentication_version": "1",
                "policy_version": "1",
                "tokens_valid_after": now,
                "verification_ref": None,
                "superseded_by": None,
            }
        )
        persist_view(environment, "identity-mappings", view)
    grant_directory(
        environment,
        directory_client,
        resource_ids[:101],
        permission_prefix="identity_mapping",
    )
    first = directory_client.get("/api/v1/identity-mappings", params={"limit": 8})
    assert first.status_code == 200, first.text
    assert first.json()["total_count"] == "101"
    assert len(first.json()["items"]) == 8 and first.json()["next_cursor"]
    second = directory_client.get(
        "/api/v1/identity-mappings", params={"limit": 8, "cursor": first.json()["next_cursor"]}
    )
    assert second.status_code == 200, second.text
    assert second.json()["total_count"] == "101"
    assert second.json()["as_of"] == first.json()["as_of"]
    filtered = directory_client.get(
        "/api/v1/identity-mappings", params={"limit": 8, "search": "SIMULATED甲组"}
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total_count"] == "50"
    empty = directory_client.get(
        "/api/v1/identity-mappings", params={"limit": 8, "search": "SIMULATED不存在"}
    )
    assert empty.status_code == 200, empty.text
    assert empty.json()["total_count"] == "0" and empty.json()["items"] == []

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from senly.contracts.identity_models import CredentialReferenceView
from starlette.testclient import TestClient

from tests.integration.identity.test_management_directory import (
    directory_client as directory_client,
)
from tests.integration.identity.test_management_directory import (
    directory_environment as directory_environment,
)
from tests.integration.identity.test_management_directory import grant_directory, persist_view
from tests.security.test_request_identity import IdentityEnvironment


def test_fr14_credential_total_counts_current_readable_records(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    now = datetime.now(UTC)
    resource_ids = [uuid4() for _ in range(103)]
    for index, resource_id in enumerate(resource_ids):
        created_at = now + timedelta(microseconds=index)
        view = CredentialReferenceView.model_validate(
            {
                "environment_id": environment.identity.environment_id,
                "organization_id": environment.identity.memberships[0].organization_id,
                "resource_id": resource_id,
                "version": "1",
                "created_by": environment.identity.principal.principal_id,
                "created_at": created_at,
                "updated_at": created_at,
                "definition": {
                    "credential_ref": uuid4(),
                    "name": "SIMULATED甲组" if index < 50 else "SIMULATED乙组",
                    "provider_ref": uuid4(),
                    "consumer_ids": [uuid4()],
                    "owner_id": environment.identity.principal.principal_id,
                    "purpose": "SIMULATED凭证目录检查",
                    "scope_ref": uuid4(),
                    "valid_from": now - timedelta(minutes=1),
                    "valid_until": now + timedelta(days=1),
                    "rotation_policy_ref": uuid4(),
                    "retention_policy_ref": uuid4(),
                },
                "state": "Pending",
                "current_version_id": None,
                "pending_version_id": None,
                "last_rotated_at": None,
                "next_rotation_at": None,
                "verification_ref": None,
                "recovery_condition_ref": None,
                "consumer_set_snapshot_ref": None,
                "effect_receipts": [],
                "versions": [],
            }
        )
        persist_view(environment, "credential-references", view)
    grant_directory(
        environment,
        directory_client,
        [resource_id for index, resource_id in enumerate(resource_ids) if index not in {98, 50}],
        permission_prefix="credential_reference",
    )
    first = directory_client.get("/api/v1/credential-references", params={"limit": 8})
    assert first.status_code == 200, first.text
    assert first.json()["total_count"] == "101"
    assert len(first.json()["items"]) == 8 and first.json()["next_cursor"]
    second = directory_client.get(
        "/api/v1/credential-references",
        params={"limit": 8, "cursor": first.json()["next_cursor"]},
    )
    assert second.status_code == 200, second.text
    assert second.json()["total_count"] == "101"
    assert second.json()["as_of"] == first.json()["as_of"]
    assert len(second.json()["items"]) == 8
    current = second.json()
    observed = first.json()["items"] + current["items"]
    for _ in range(5):
        response = directory_client.get(
            "/api/v1/credential-references",
            params={"limit": 8, "cursor": current["next_cursor"]},
        )
        assert response.status_code == 200, response.text
        current = response.json()
        assert current["total_count"] == "101" and len(current["items"]) == 8
        observed.extend(current["items"])
    visible_ids = {item["resource_id"] for item in observed}
    assert str(resource_ids[98]) not in visible_ids and str(resource_ids[50]) not in visible_ids
    filtered = directory_client.get(
        "/api/v1/credential-references", params={"limit": 8, "search": "SIMULATED甲组"}
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total_count"] == "50"
    empty = directory_client.get(
        "/api/v1/credential-references", params={"limit": 8, "search": "SIMULATED不存在"}
    )
    assert empty.status_code == 200, empty.text
    assert empty.json()["total_count"] == "0" and empty.json()["items"] == []

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event
from uuid import uuid4

import httpx2 as httpx
import pytest
from senly.contracts.identity_models import IdentityMappingView
from senly.identity.postgres import PostgresIdentityStore
from sqlalchemy import MetaData, Table, insert, text, update
from starlette.testclient import TestClient

from tests.integration.identity.test_management_directory import (
    directory_client as directory_client,
)
from tests.integration.identity.test_management_directory import (
    directory_environment as directory_environment,
)
from tests.integration.identity.test_management_directory import (
    grant_directory,
    persist_view,
    seed_organization,
)
from tests.security.test_request_identity import IdentityEnvironment


@pytest.mark.parametrize("operation", ["listing", "export"])
def test_fr14_region_query_waits_for_organization_update(
    directory_environment: IdentityEnvironment, directory_client: TestClient, operation: str
) -> None:
    environment = directory_environment
    region = uuid4()
    organization = seed_organization(environment, "SIMULATED地区组织", region)
    now = datetime.now(UTC)
    mapping = IdentityMappingView.model_validate(
        {
            **organization.model_dump(),
            "resource_id": uuid4(),
            "definition": {
                "identity_provider_id": uuid4(),
                "external_subject": "SIMULATED-region-lock",
                "employee_id": "SIMULATED-region-lock",
                "display_name": "SIMULATED地区员工",
                "employment_state": "Active",
                "memberships": [
                    {
                        "membership_id": uuid4(),
                        "organization_id": organization.resource_id,
                        "position_id": uuid4(),
                        "legal_entity_id": None,
                        "store_id": None,
                        "cost_center_id": None,
                        "role_ids": [],
                        "valid_from": now,
                        "valid_until": None,
                        "source": organization.definition.source.model_dump(),
                        "decision_ref": uuid4(),
                    }
                ],
                "allowed_client_ids": [environment.settings.client_id],
                "source": organization.definition.source.model_dump(),
            },
            "principal_id": environment.identity.principal.principal_id,
            "authentication_version": "1",
            "policy_version": "1",
            "tokens_valid_after": now,
            "superseded_by": None,
        }
    )
    persist_view(environment, "identity-mappings", mapping)
    grant_directory(
        environment,
        directory_client,
        [mapping.resource_id],
        permission_prefix="identity_mapping",
        export_allowed=True,
    )
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    metadata = MetaData(schema="identity")
    resource = Table("managed_resource", metadata, autoload_with=store.engine)
    revision = Table("managed_revision", metadata, autoload_with=store.engine)
    started = Event()

    def read() -> httpx.Response:
        started.set()
        if operation == "listing":
            return directory_client.get(
                "/api/v1/identity-mappings", params={"region_ref": str(region)}
            )
        return directory_client.post(
            "/api/v1/identity-mappings/export",
            headers={
                "Origin": "https://localhost",
                "X-CSRF-Token": directory_client.cookies["senly_csrf"],
                "Idempotency-Key": "SIMULATED-region-export-lock",
            },
            json={
                "filters": {"region_ref": str(region)},
                "selected_ids": [str(mapping.resource_id)],
                "purpose": environment.identity.grants[0].purpose,
                "expected_scope_version": "1",
            },
        )

    with ThreadPoolExecutor(max_workers=1) as executor:
        with store.transaction() as connection:
            connection.execute(
                text("SELECT set_config('senly.organization_id',:organization,true)"),
                {"organization": str(organization.organization_id)},
            )
            connection.execute(
                text("SELECT identity.lock_directory_exclusive(:environment,:organization,:kind)"),
                {
                    "environment": organization.environment_id,
                    "organization": organization.organization_id,
                    "kind": "organizations",
                },
            )
            future = executor.submit(read)
            assert started.wait(5)
            deadline = time.monotonic() + 10
            waiting = False
            while time.monotonic() < deadline and not future.done():
                waiting = bool(
                    connection.scalar(
                        text(
                            "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype='advisory' "
                            "AND NOT granted)"
                        )
                    )
                )
                if waiting:
                    break
                time.sleep(0.05)
            assert waiting and not future.done()
            updated_at = datetime.now(UTC)
            changed = organization.model_copy(
                update={
                    "version": "2",
                    "updated_at": updated_at,
                    "definition": organization.definition.model_copy(
                        update={"region_ref": uuid4()}
                    ),
                }
            )
            payload = changed.model_dump(mode="json")
            connection.execute(
                update(resource)
                .where(resource.c.resource_id == organization.resource_id)
                .values(version=2, payload=payload, updated_at=updated_at)
            )
            connection.execute(
                insert(revision).values(
                    environment_id=organization.environment_id,
                    organization_id=organization.organization_id,
                    resource_id=organization.resource_id,
                    version=2,
                    payload=payload,
                    actor_id=organization.created_by,
                    operation_id="SIMULATED-region-update",
                    request_hash="c" * 64,
                    created_at=updated_at,
                )
            )
        response = future.result(timeout=30)
    if operation == "listing":
        assert response.status_code == 200, response.text
        assert response.json()["total_count"] == "0"
    else:
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "IDENTITY_EXPORT_SELECTION_CHANGED"

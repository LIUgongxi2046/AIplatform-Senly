import hashlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import rfc8785
from senly.identity.models import ResourceGrant
from starlette.testclient import TestClient

from tests.acceptance.asset_support import publish_revision as publish_revision
from tests.security.test_request_identity import IdentityEnvironment


def grant_permissions(
    environment: IdentityEnvironment, resource: UUID, actions: tuple[str, ...]
) -> None:
    record = environment.identity
    organization = record.memberships[0].organization_id
    now = datetime.now(UTC)
    grants = tuple(
        ResourceGrant(
            environment_id=record.environment_id,
            organization_id=organization,
            resource_id=resource,
            action=action,
            purpose="SIMULATED-FR31",
            grant_id=uuid4(),
            valid_from=now - timedelta(minutes=1),
            valid_until=now + timedelta(hours=1),
            revoked_at=None,
            approval_ref=uuid4(),
        )
        for action in actions
    )
    updated = record.model_copy(
        update={
            "grants": (*record.grants, *grants),
            "policy_version": str(int(record.policy_version) + 1),
        }
    )
    environment.identity = updated
    environment.store.put_identity(updated)


def policy_body(environment: IdentityEnvironment) -> dict[str, Any]:
    return {
        "kind": "SEPARATION_POLICY",
        "schema_version": "1.0.0",
        "content": {
            "kind": "SEPARATION_POLICY",
            "name": "SIMULATED独立接收职责",
            "owner_id": str(environment.identity.principal.principal_id),
            "scope_ref": str(environment.identity.memberships[0].organization_id),
            "source_policy_ref": str(uuid4()),
            "rules": [],
        },
    }


def permission_body(environment: IdentityEnvironment) -> dict[str, Any]:
    organization = str(environment.identity.memberships[0].organization_id)
    now = datetime.now(UTC)
    return {
        "kind": "PERMISSION_SET",
        "schema_version": "1.0.0",
        "content": {
            "kind": "PERMISSION_SET",
            "name": "SIMULATED岗位权限集合",
            "role_id": str(uuid4()),
            "owner_id": str(environment.identity.principal.principal_id),
            "grantable_scope_ref": organization,
            "source_policy_ref": str(uuid4()),
            "entries": [
                {
                    "resource_kind": "API",
                    "resource_id": str(uuid4()),
                    "resource_revision": "1",
                    "actions": ["run.read"],
                    "scope_ref": organization,
                    "purpose": "SIMULATED-FR31",
                    "valid_from": (now - timedelta(minutes=1)).isoformat(),
                    "expires_at": (now + timedelta(hours=1)).isoformat(),
                    "source_permission_ref": None,
                }
            ],
        },
    }


def test_authorized_employee_registers_versioned_identity_policy_content(
    environment: IdentityEnvironment, asset_client: TestClient
) -> None:
    organization = environment.identity.memberships[0].organization_id
    grant_permissions(environment, organization, ("asset_content.create",))
    body = policy_body(environment)
    response = asset_client.post(
        "/api/v1/asset-contents",
        json=body,
        headers={
            "Authorization": "Bearer " + environment.token(),
            "Idempotency-Key": "SIMULATED-FR31-policy-content",
        },
    )
    assert response.status_code == 201
    content = response.json()
    assert content["content"] == body["content"]
    assert content["created_by"] == str(environment.identity.principal.principal_id)
    assert content["checksum"] == hashlib.sha256(rfc8785.dumps(body["content"])).hexdigest()
    duplicate = asset_client.post(
        "/api/v1/asset-contents",
        json=body,
        headers={
            "Authorization": "Bearer " + environment.token(),
            "Idempotency-Key": "SIMULATED-FR31-policy-content",
        },
    )
    assert duplicate.status_code == 201 and duplicate.json() == content


def create_revision(
    environment: IdentityEnvironment,
    client: TestClient,
    content_body: dict[str, Any] | None = None,
) -> tuple[dict[str, str], dict[str, Any], dict[str, Any]]:
    organization = environment.identity.memberships[0].organization_id
    grant_permissions(environment, organization, ("asset_content.create", "asset_revision.create"))
    headers = {"Authorization": "Bearer " + environment.token()}
    body = policy_body(environment) if content_body is None else content_body
    response = client.post(
        "/api/v1/asset-contents",
        json=body,
        headers={**headers, "Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 201
    content = response.json()
    grant_permissions(environment, UUID(content["content_id"]), ("asset_content.read",))
    response = client.post(
        "/api/v1/asset-revisions",
        json={
            "asset_id": None,
            "revision": "1",
            "kind": body["kind"],
            "schema_version": "1.0.0",
            "content_ref": content["content_id"],
        },
        headers={**headers, "Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 201
    revision = response.json()
    grant_permissions(
        environment,
        UUID(revision["asset_revision_id"]),
        (
            "asset_revision.read",
            "asset_revision.validate",
            "asset_revision.submit",
            "asset_revision.review",
            "asset_revision.publish",
            "asset_revision.disable",
        ),
    )
    return headers, revision, content


@pytest.mark.parametrize("body_factory", [policy_body, permission_body])
def test_current_authority_reads_reviewed_published_content_and_disable_preserves_history(
    environment: IdentityEnvironment,
    asset_client: TestClient,
    body_factory: Callable[[IdentityEnvironment], dict[str, Any]],
) -> None:
    headers, revision, content = create_revision(
        environment, asset_client, body_factory(environment)
    )
    path = "/api/v1/asset-revisions/" + revision["asset_revision_id"]
    unpublished = asset_client.get(path + "/content", headers=headers)
    assert unpublished.status_code == 409
    published = publish_revision(asset_client, headers, revision)
    reread = asset_client.get(path, headers=headers)
    assert reread.status_code == 200 and reread.json() == published
    assert reread.headers["ETag"] == '"5"'
    consumed = asset_client.get(path + "/content", headers=headers)
    assert consumed.status_code == 200
    assert consumed.json() == {"revision": published, "content": content}
    disabled = asset_client.post(
        path + "/disable",
        json={
            "revision": "1",
            "reason": "SIMULATED职责范围调整",
            "effective_at": datetime.now(UTC).isoformat(),
            "open_work_snapshot_ref": str(uuid4()),
            "handoff_ref": None,
        },
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"5"'},
    )
    assert disabled.status_code == 200 and disabled.json()["status"] == "Disabled"
    assert asset_client.get(path + "/content", headers=headers).status_code == 409
    historical = asset_client.get(path, headers=headers)
    assert historical.status_code == 200
    assert historical.json()["checksum"] == content["checksum"]
    assert historical.json()["review_ref"] == published["review_ref"]
    raw = asset_client.get("/api/v1/asset-contents/" + content["content_id"], headers=headers)
    assert raw.status_code == 200 and raw.json() == content


def test_unvalidated_publish_stale_versions_and_current_revocation_are_rejected(
    environment: IdentityEnvironment, asset_client: TestClient
) -> None:
    headers, revision, _ = create_revision(environment, asset_client)
    path = "/api/v1/asset-revisions/" + revision["asset_revision_id"]
    body: dict[str, Any] = {
        "revision": "1",
        "reason": "SIMULATED发布请求",
        "review_ref": str(uuid4()),
        "evaluation_ref": str(uuid4()),
        "dependency_versions": [],
    }
    missing = asset_client.post(
        path + "/publish",
        json=body,
        headers={**headers, "Idempotency-Key": str(uuid4())},
    )
    assert missing.status_code == 428
    rejected = asset_client.post(
        path + "/publish",
        json=body,
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
    )
    assert rejected.status_code == 409
    assert asset_client.get(path, headers=headers).json() == revision
    checked = asset_client.post(
        path + "/validate",
        json={"revision": "1", "dependency_versions": []},
        headers={**headers, "Idempotency-Key": "SIMULATED-validation", "If-Match": '"1"'},
    )
    assert checked.status_code == 200
    repeated = asset_client.post(
        path + "/validate",
        json={"revision": "1", "dependency_versions": []},
        headers={**headers, "Idempotency-Key": "SIMULATED-validation", "If-Match": '"1"'},
    )
    assert repeated.status_code == 200 and repeated.json() == checked.json()
    stale = asset_client.post(
        path + "/validate",
        json={"revision": "1", "dependency_versions": []},
        headers={**headers, "Idempotency-Key": "SIMULATED-other", "If-Match": '"1"'},
    )
    assert stale.status_code == 409
    record = environment.identity
    current = record.model_copy(
        update={
            "grants": tuple(
                item
                for item in record.grants
                if str(item.resource_id) != revision["asset_revision_id"]
            ),
            "policy_version": str(int(record.policy_version) + 1),
        }
    )
    environment.identity = current
    environment.store.put_identity(current)
    assert asset_client.get(path, headers=headers).status_code == 403


def test_directories_preserve_scope_filters_and_current_page_authority(
    environment: IdentityEnvironment, asset_client: TestClient
) -> None:
    headers, first, _ = create_revision(environment, asset_client)
    _, second, _ = create_revision(environment, asset_client)
    organization = environment.identity.memberships[0].organization_id
    grant_permissions(environment, organization, ("asset_revision.read", "asset_content.read"))
    listing = asset_client.get(
        "/api/v1/asset-revisions?kind=SEPARATION_POLICY&limit=1", headers=headers
    )
    assert listing.status_code == 200
    page = listing.json()
    assert [item["asset_revision_id"] for item in page["items"]] == [second["asset_revision_id"]]
    assert page["next_cursor"] is not None
    resumed = asset_client.get(
        "/api/v1/asset-revisions",
        params={"kind": "SEPARATION_POLICY", "limit": 1, "cursor": page["next_cursor"]},
        headers=headers,
    )
    assert resumed.status_code == 200
    assert [item["asset_revision_id"] for item in resumed.json()["items"]] == [
        first["asset_revision_id"]
    ]
    assert resumed.json()["next_cursor"] is None
    wrong_filter = asset_client.get(
        "/api/v1/asset-revisions",
        params={"kind": "PERMISSION_SET", "cursor": page["next_cursor"]},
        headers=headers,
    )
    assert wrong_filter.status_code == 403
    invalid = asset_client.get("/api/v1/asset-revisions?cursor=invalid", headers=headers)
    assert invalid.status_code == 410
    contents = asset_client.get("/api/v1/asset-contents", headers=headers)
    assert contents.status_code == 200 and len(contents.json()["items"]) == 2
    empty = asset_client.get("/api/v1/asset-revisions?status=Published", headers=headers)
    assert empty.status_code == 200 and empty.json()["items"] == []
    invalid_status = asset_client.get("/api/v1/asset-revisions?status=invalid", headers=headers)
    assert invalid_status.status_code == 422


def test_concurrent_identical_content_requests_return_one_persistent_resource(
    environment: IdentityEnvironment, asset_client: TestClient
) -> None:
    organization = environment.identity.memberships[0].organization_id
    grant_permissions(environment, organization, ("asset_content.create",))
    body = policy_body(environment)
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-FR31-concurrent-content",
    }

    def send(_index: int) -> dict[str, Any]:
        response = asset_client.post("/api/v1/asset-contents", json=body, headers=headers)
        assert response.status_code == 201
        return response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(send, range(2)))
    assert results[0] == results[1]
    conflict = asset_client.post(
        "/api/v1/asset-contents",
        json={**body, "content": {**body["content"], "name": "SIMULATED不同正文"}},
        headers=headers,
    )
    assert conflict.status_code == 409


def test_unknown_kind_and_invalid_policy_content_are_rejected_without_creating_versions(
    environment: IdentityEnvironment, asset_client: TestClient
) -> None:
    organization = environment.identity.memberships[0].organization_id
    grant_permissions(environment, organization, ("asset_content.create",))
    body = permission_body(environment)
    candidates: tuple[dict[str, Any], ...] = (
        {**body, "kind": "UNREGISTERED"},
        {**body, "schema_version": "9.0.0"},
        {**body, "content": {**body["content"], "entries": []}},
        {**body, "content": {**body["content"], "effective": True}},
    )
    for candidate in candidates:
        response = asset_client.post(
            "/api/v1/asset-contents",
            json=candidate,
            headers={
                "Authorization": "Bearer " + environment.token(),
                "Idempotency-Key": str(uuid4()),
            },
        )
        assert response.status_code == 422
        assert response.json()["retryable"] is False


def test_permission_set_preserves_distinct_resource_versions_and_actions(
    environment: IdentityEnvironment, asset_client: TestClient
) -> None:
    body = permission_body(environment)
    entries = body["content"]["entries"]
    entries.append({**entries[0], "resource_revision": "2", "actions": ["run.cancel"]})
    headers, revision, _ = create_revision(environment, asset_client, body)
    published = publish_revision(asset_client, headers, revision)
    result = asset_client.get(
        "/api/v1/asset-revisions/" + published["asset_revision_id"] + "/content", headers=headers
    )
    assert result.status_code == 200
    assert result.json()["content"]["content"]["entries"] == entries

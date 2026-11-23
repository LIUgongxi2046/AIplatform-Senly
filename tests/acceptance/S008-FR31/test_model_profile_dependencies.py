from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID, uuid4

from starlette.testclient import TestClient
from test_asset_revisions import create_revision, grant_permissions, publish_revision

from tests.engineering.test_model_verification_assets import verification_contents
from tests.security.test_request_identity import IdentityEnvironment


def test_model_profile_requires_current_published_input_and_fixed_digest(
    environment: IdentityEnvironment, asset_client: TestClient
) -> None:
    record = environment.identity
    profile, input_content = verification_contents(
        record.environment_id,
        record.memberships[0].organization_id,
        record.principal.principal_id,
        "SIMULATED-FR31",
    )
    headers, input_revision, saved_input = create_revision(
        environment,
        asset_client,
        {"kind": "MODEL_VERIFICATION_INPUT", "schema_version": "1.0.0", "content": input_content},
    )
    input_path = "/api/v1/asset-revisions/" + input_revision["asset_revision_id"]
    profile["input_ref"] = input_revision["asset_revision_id"]
    profile["input_checksum"] = saved_input["checksum"]
    _, draft, _ = create_revision(
        environment,
        asset_client,
        {"kind": "MODEL_VERIFICATION_PROFILE", "schema_version": "1.0.0", "content": profile},
    )
    path = "/api/v1/asset-revisions/" + draft["asset_revision_id"]
    unpublished = asset_client.post(
        path + "/validate",
        json={"revision": "1", "dependency_versions": []},
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
    )
    assert unpublished.status_code == 409, unpublished.text
    published_input = publish_revision(asset_client, headers, input_revision)
    grant_permissions(environment, UUID(input_revision["asset_id"]), ("asset_revision.read",))
    missing = asset_client.post(
        path + "/validate",
        json={"revision": "1", "dependency_versions": []},
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
    )
    assert missing.status_code == 409, missing.text
    assert missing.json()["code"] == "MODEL_INPUT_DEPENDENCY_REQUIRED"
    dependencies = [{"resource_id": input_revision["asset_id"], "version": "1"}]
    mismatched = deepcopy(profile)
    mismatched["input_checksum"] = "0" * 64
    _, invalid, _ = create_revision(
        environment,
        asset_client,
        {"kind": "MODEL_VERIFICATION_PROFILE", "schema_version": "1.0.0", "content": mismatched},
    )
    rejected = asset_client.post(
        "/api/v1/asset-revisions/" + invalid["asset_revision_id"] + "/validate",
        json={"revision": "1", "dependency_versions": dependencies},
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
    )
    assert rejected.status_code == 409, rejected.text
    assert rejected.json()["code"] == "MODEL_INPUT_BINDING_CHANGED"
    published = publish_revision(asset_client, headers, draft, dependencies)
    assert published_input["revision"] == published["revision"] == "1"
    assert published_input["version"] == published["version"] == "5"
    original = asset_client.get(path + "/content", headers=headers)
    assert original.status_code == 200, original.text
    assert original.json()["content"]["content"] == profile
    current = environment.identity
    environment.identity = current.model_copy(
        update={
            "grants": tuple(
                item
                for item in current.grants
                if item.resource_id != UUID(input_revision["asset_revision_id"])
                or item.action != "asset_revision.read"
            ),
            "policy_version": str(int(current.policy_version) + 1),
        }
    )
    environment.store.put_identity(environment.identity)
    assert asset_client.get(path + "/content", headers=headers).status_code == 403
    grant_permissions(
        environment, UUID(input_revision["asset_revision_id"]), ("asset_revision.read",)
    )
    assert asset_client.get(path + "/content", headers=headers).status_code == 200
    disabled = asset_client.post(
        input_path + "/disable",
        json={
            "revision": "1",
            "reason": "SIMULATED输入停止使用",
            "effective_at": datetime.now(UTC).isoformat(),
            "open_work_snapshot_ref": str(uuid4()),
            "handoff_ref": None,
        },
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"5"'},
    )
    assert disabled.status_code == 200, disabled.text
    assert asset_client.get(path + "/content", headers=headers).status_code == 409
    history = asset_client.get(path, headers=headers)
    assert history.status_code == 200
    assert history.json()["checksum"] == published["checksum"]

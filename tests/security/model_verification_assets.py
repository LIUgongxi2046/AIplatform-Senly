from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

from senly.contracts.catalog_models import AssetContentView, AssetRevisionView
from starlette.testclient import TestClient

type Grant = Callable[[UUID, tuple[str, ...]], None]
type Profile = Callable[[AssetRevisionView, AssetContentView], dict[str, Any]]


def publish_verification_assets(
    client: TestClient,
    headers: dict[str, str],
    organization_id: UUID,
    grant: Grant,
    input_content: dict[str, Any],
    build_profile: Profile,
) -> tuple[AssetRevisionView, AssetContentView, AssetRevisionView, AssetContentView]:
    grant(organization_id, ("asset_content.create", "asset_revision.create"))

    def publish(
        kind: str, content: dict[str, Any], dependencies: list[dict[str, str]]
    ) -> tuple[AssetRevisionView, AssetContentView]:
        response = client.post(
            "/api/v1/asset-contents",
            json={"kind": kind, "schema_version": "1.0.0", "content": content},
            headers={**headers, "Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 201, response.text
        saved = AssetContentView.model_validate(response.json())
        grant(saved.content_id, ("asset_content.read",))
        response = client.post(
            "/api/v1/asset-revisions",
            json={
                "asset_id": None,
                "revision": "1",
                "kind": kind,
                "schema_version": "1.0.0",
                "content_ref": str(saved.content_id),
            },
            headers={**headers, "Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 201, response.text
        created = AssetRevisionView.model_validate(response.json())
        grant(
            created.asset_revision_id,
            (
                "asset_revision.read",
                "asset_revision.validate",
                "asset_revision.submit",
                "asset_revision.review",
                "asset_revision.publish",
            ),
        )
        path = f"/api/v1/asset-revisions/{created.asset_revision_id}"
        validated = client.post(
            path + "/validate",
            json={"revision": "1", "dependency_versions": dependencies},
            headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
        )
        assert validated.status_code == 200 and validated.json()["passed"] is True, validated.text
        evaluation = validated.json()["validation_id"]
        submitted = client.post(
            path + "/submit",
            json={
                "revision": "1",
                "reason": "SIMULATED提交",
                "evaluation_ref": evaluation,
                "dependency_versions": dependencies,
            },
            headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"2"'},
        )
        assert submitted.status_code == 202, submitted.text
        reviewed = client.post(
            path + "/review",
            json={
                "revision": "1",
                "reason": "SIMULATED审核",
                "evaluation_ref": evaluation,
                "decision": "APPROVE",
                "evidence_refs": ["SIMULATED审核依据"],
            },
            headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"3"'},
        )
        assert reviewed.status_code == 200, reviewed.text
        published = client.post(
            path + "/publish",
            json={
                "revision": "1",
                "reason": "SIMULATED发布",
                "review_ref": reviewed.json()["review_ref"],
                "evaluation_ref": evaluation,
                "dependency_versions": dependencies,
            },
            headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"4"'},
        )
        assert published.status_code == 200, published.text
        return AssetRevisionView.model_validate(published.json()), saved

    input_revision, input_saved = publish("MODEL_VERIFICATION_INPUT", input_content, [])
    grant(input_revision.asset_id, ("asset_revision.read",))
    profile_content = build_profile(input_revision, input_saved)
    assert profile_content["input_ref"] == str(input_revision.asset_revision_id)
    assert profile_content["input_checksum"] == input_saved.checksum
    dependencies = [
        {"resource_id": str(input_revision.asset_id), "version": input_revision.revision}
    ]
    profile_revision, profile_saved = publish(
        "MODEL_VERIFICATION_PROFILE", profile_content, dependencies
    )
    return profile_revision, profile_saved, input_revision, input_saved

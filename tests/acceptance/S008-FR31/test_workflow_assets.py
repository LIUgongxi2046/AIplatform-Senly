from copy import deepcopy
from typing import Any
from uuid import UUID, uuid4

from starlette.testclient import TestClient
from test_asset_revisions import grant_permissions

from tests.security.test_request_identity import IdentityEnvironment


def graph() -> dict[str, Any]:
    return {
        "nodes": [
            {"id": "start", "kind": "start", "title": "接收门店数据", "x": 130, "y": 100},
            {"id": "branch", "kind": "if-else", "title": "核对库存", "x": 370, "y": 100,
             "configuration": {"变量": "stock", "运算符": "小于", "比较值": 8}},
            {"id": "review", "kind": "human-input", "title": "人工复核", "x": 610, "y": 270},
            {"id": "result", "kind": "end", "title": "交付结果", "x": 850, "y": 100},
        ],
        "edges": [
            {"id": "e1", "source_id": "start", "target_id": "branch", "condition": "完成"},
            {"id": "e2", "source_id": "branch", "target_id": "review", "condition": "IF"},
            {"id": "e3", "source_id": "branch", "target_id": "result", "condition": "ELSE"},
            {"id": "e4", "source_id": "review", "target_id": "result", "condition": "批准"},
        ],
        "notes": ["检查当前组织的门店库存"],
    }


def test_workflow_draft_has_immutable_graph_and_validates_complete_flow(
    environment: IdentityEnvironment, asset_client: TestClient,
) -> None:
    organization = environment.identity.memberships[0].organization_id
    grant_permissions(environment, organization, ("asset_content.create", "asset_revision.create"))
    headers = {"Authorization": "Bearer " + environment.token()}

    def register(document: dict[str, Any], key: str):
        return asset_client.post(
            "/api/v1/asset-contents",
            json={"kind": "WORKFLOW", "schema_version": "1.0.0", "content": document},
            headers={**headers, "Idempotency-Key": key},
        )

    def revise(document: dict[str, Any], asset_id: str | None = None) -> dict[str, Any]:
        key = str(uuid4())
        content = register(document, key)
        assert content.status_code == 201, content.text
        assert register(document, key).json() == content.json()
        content_id = content.json()["content_id"]
        grant_permissions(environment, UUID(content_id), ("asset_content.read",))
        revision = asset_client.post(
            "/api/v1/asset-revisions",
            json={
                "asset_id": asset_id, "revision": "1" if asset_id is None else "2",
                "kind": "WORKFLOW", "schema_version": "1.0.0", "content_ref": content_id,
            },
            headers={**headers, "Idempotency-Key": str(uuid4())},
        )
        assert revision.status_code == 201, revision.text
        assert asset_client.get("/api/v1/asset-contents/" + content_id, headers=headers).json()[
            "content"
        ] == document
        return revision.json()

    def validate(revision: dict[str, Any]):
        revision_id = revision["asset_revision_id"]
        grant_permissions(environment, UUID(revision_id), ("asset_revision.validate",))
        return asset_client.post(
            f"/api/v1/asset-revisions/{revision_id}/validate",
            json={"revision": revision["revision"], "dependency_versions": []},
            headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
        )

    incomplete: dict[str, Any] = {
        "nodes": graph()["nodes"][:2], "edges": graph()["edges"][:1], "notes": [],
    }
    draft = revise(incomplete)
    draft_ref = UUID(draft["asset_revision_id"])
    grant_permissions(environment, draft_ref, ("asset_revision.submit",))
    unvalidated = asset_client.post(
        f"/api/v1/asset-revisions/{draft_ref}/submit",
        json={
            "revision": "1", "reason": "SIMULATED 申请审核", "evaluation_ref": None,
            "dependency_versions": [],
        },
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
    )
    assert unvalidated.status_code == 409, unvalidated.text
    assert unvalidated.json()["code"] == "ASSET_VALIDATION_REQUIRED"
    rejected = validate(draft)
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["code"] == "WORKFLOW_BRANCH_INVALID"
    grant_permissions(environment, UUID(draft["asset_id"]), ("asset_revision.create",))
    completed = revise(graph(), draft["asset_id"])
    accepted = validate(completed)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["passed"] is True
    assert accepted.json()["checksum"] == completed["checksum"] != draft["checksum"]
    completed_ref = UUID(completed["asset_revision_id"])
    grant_permissions(environment, completed_ref, ("asset_revision.submit",))
    submitted = asset_client.post(
        f"/api/v1/asset-revisions/{completed_ref}/submit",
        json={
            "revision": "2", "reason": "SIMULATED 申请审核",
            "evaluation_ref": accepted.json()["validation_id"], "dependency_versions": [],
        },
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"2"'},
    )
    assert submitted.status_code == 202, submitted.text
    assert submitted.json()["status"] == "ReviewPending"
    original = asset_client.get("/api/v1/asset-contents/" + draft["content_ref"], headers=headers)
    assert original.json()["content"] == incomplete

    unknown = deepcopy(graph())
    unknown["nodes"][0]["kind"] = "unregistered"
    assert register(unknown, str(uuid4())).json()["code"] == "WORKFLOW_NODE_UNREGISTERED"
    dangling = deepcopy(graph())
    dangling["edges"][0]["target_id"] = "missing"
    assert register(dangling, str(uuid4())).json()["code"] == "WORKFLOW_EDGE_INVALID"
    cycle = deepcopy(graph())
    cycle["edges"][3]["target_id"] = "branch"
    assert register(cycle, str(uuid4())).json()["code"] == "WORKFLOW_GRAPH_CYCLE"

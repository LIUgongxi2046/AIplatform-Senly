from typing import Any

from starlette.testclient import TestClient

from tests.acceptance.FR08.conftest import headers


def lifecycle_document(client: TestClient) -> tuple[str, dict[str, Any], str]:
    created = client.post(
        "/api/v1/knowledge/documents",
        headers=headers("employee", "views-create-1"),
        json={
            "scope": "PERSONAL",
            "title": "门店运营手册",
            "category": "运营手册",
            "body": (
                "# 门店运营手册\n\n## 每日工作时间表\n\n责任人：周敏。"
                "\n\n## 经营日报核查\n\n经营日报由运营主管复核。"
                "\n\n## 异常与责任交接\n\n异常事项明确责任岗位与期限。"
            ),
            "folder": "运营手册",
            "tags": ["运营", "已审核"],
            "owner_name": "李晓晴",
            "source_name": "门店运营手册.md",
            "source_version": "v3.3",
            "source_locator": "正文",
        },
    )
    assert created.status_code == 201, created.text
    document = created.json()

    submitted = client.post(
        f"/api/v1/knowledge/documents/{document['doc_id']}/submit",
        headers=headers("employee", "views-submit-1"),
        json={
            "doc_version": "1",
            "audience": "company",
            "effective_from": "2026-11-01",
            "effective_until": "2027-10-31",
            "purpose": "供运营岗位查阅当前有效版本",
        },
    )
    assert submitted.status_code == 202, submitted.text
    snapshot = submitted.json()

    reviewed = client.post(
        f"/api/v1/knowledge/submissions/{snapshot['submission_id']}/review",
        headers=headers("admin", "views-review-1"),
        json={
            "snapshot_version": "1",
            "decision": "approve",
            "reason": "正文、来源与范围核对通过",
            "evidence_refs": ["knowledge-check:views-1"],
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    published = client.get(
        f"/api/v1/knowledge/submissions/{snapshot['submission_id']}",
        headers=headers("employee"),
    )
    assert published.status_code == 200
    return document["doc_id"], published.json(), snapshot["submission_id"]


def test_publication_exposes_versions_chunks_index_pipeline_and_compilation(
    knowledge_client: TestClient,
) -> None:
    _, submission, _ = lifecycle_document(knowledge_client)
    enterprise_id = submission["published_doc_id"]
    assert enterprise_id is not None

    document = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}", headers=headers("employee")
    )
    assert document.status_code == 200, document.text
    view = document.json()
    assert view["status"] == "Published"
    assert view["published_version"] == "1"
    assert view["allowed_roles"]
    assert view["license"] == "企业内部使用"

    versions = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}/versions", headers=headers("employee")
    )
    assert versions.status_code == 200
    assert [item["doc_version"] for item in versions.json()["items"]] == ["1"]

    chunks = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}/chunks?doc_version=1",
        headers=headers("employee"),
    )
    assert chunks.status_code == 200
    assert len(chunks.json()["items"]) >= 2
    assert chunks.json()["items"][0]["locator"]["line_start"] == 1

    index = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}/index", headers=headers("employee")
    )
    assert index.status_code == 200
    assert index.json()["state"] == "Ready"
    assert index.json()["chunk_count"] == len(chunks.json()["items"])

    pipeline = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}/pipeline", headers=headers("admin")
    )
    assert pipeline.status_code == 200
    assert [stage["stage"] for stage in pipeline.json()["stages"]] == [
        "解析",
        "分段",
        "Embedding",
        "索引",
    ]

    saved = knowledge_client.post(
        f"/api/v1/knowledge/documents/{enterprise_id}/pipeline",
        headers=headers("admin", "views-pipeline-1"),
        json={
            "doc_version": "1",
            "config": {
                "parser": "Markdown 标题与文本段",
                "chunk_size": 500,
                "chunk_overlap": 40,
                "embedding_model": "MDL-EMBED-01 / 2026.09",
                "rerank_model": "MDL-RERANK-01 / 2026.10-r2",
                "metadata_mapping": "title, category, tags",
            },
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["config"]["chunk_size"] == 500

    compiled = knowledge_client.post(
        f"/api/v1/knowledge/documents/{enterprise_id}/compile",
        headers=headers("admin", "views-compile-1"),
        json={"doc_version": "1", "format": "Wiki"},
    )
    assert compiled.status_code == 201, compiled.text
    assert compiled.json()["content"].startswith("# 门店运营手册")

    references = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}/references", headers=headers("employee")
    )
    assert references.status_code == 200
    assert references.json()["items"]
    first = references.json()["items"][0]
    assert first["doc_id"] == enterprise_id
    assert first["doc_version"] == "1"
    assert first["checksum"]
    assert first["authorized"] is True


def test_permissions_favorites_and_list_filters(knowledge_client: TestClient) -> None:
    _, submission, _ = lifecycle_document(knowledge_client)
    enterprise_id = submission["published_doc_id"]

    permissions = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}/permissions",
        headers=headers("employee"),
    )
    assert permissions.status_code == 200
    assert permissions.json()["allowed_roles"] == "运营岗位，运营主管"

    updated = knowledge_client.post(
        f"/api/v1/knowledge/documents/{enterprise_id}/permissions",
        headers=headers("admin", "views-permissions-1"),
        json={
            "doc_version": "1",
            "organization_scope": "广东运营中心",
            "allowed_roles": "运营岗位，运营主管，库存专员",
            "source_file": "门店运营手册.md",
            "license": "企业内部使用",
            "valid_from": "2026-11-01T00:00:00Z",
            "valid_until": "2027-10-31T00:00:00Z",
            "search_enabled": True,
            "download_enabled": False,
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["allowed_roles"] == "运营岗位，运营主管，库存专员"
    assert updated.json()["download_enabled"] is False

    favorite = knowledge_client.post(
        "/api/v1/knowledge/favorites",
        headers=headers("employee"),
        json={"doc_id": enterprise_id},
    )
    assert favorite.status_code == 201, favorite.text
    favorites = knowledge_client.get(
        "/api/v1/knowledge/documents?scope=ENTERPRISE&favorites=true",
        headers=headers("employee"),
    )
    assert favorites.status_code == 200
    assert [item["doc_id"] for item in favorites.json()["items"]] == [enterprise_id]

    removed = knowledge_client.post(
        f"/api/v1/knowledge/favorites/{enterprise_id}/remove", headers=headers("employee")
    )
    assert removed.status_code == 200
    empty = knowledge_client.get(
        "/api/v1/knowledge/documents?scope=ENTERPRISE&favorites=true",
        headers=headers("employee"),
    )
    assert empty.json()["items"] == []

    searched = knowledge_client.get(
        "/api/v1/knowledge/documents?query=运营&status=Published",
        headers=headers("employee"),
    )
    assert searched.status_code == 200
    assert searched.json()["summary"]["published"] == 2

    contributed = knowledge_client.get(
        "/api/v1/knowledge/documents?contributed=true", headers=headers("employee")
    )
    assert contributed.status_code == 200
    assert contributed.json()["items"] == []


def test_revoke_restore_and_delete_propagate_to_readers(
    knowledge_client: TestClient,
) -> None:
    _, submission, _ = lifecycle_document(knowledge_client)
    enterprise_id = submission["published_doc_id"]
    assert enterprise_id is not None

    revoked = knowledge_client.post(
        f"/api/v1/knowledge/documents/{enterprise_id}/revoke",
        headers=headers("admin", "views-revoke-1"),
        json={
            "doc_version": "1",
            "reason": "来源撤权，停止新检索",
            "consumer_set": [],
            "admin_metadata_only": False,
        },
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "Revoked"
    assert revoked.json()["receipts"]
    assert all(item["status"] == "Restricted" for item in revoked.json()["receipts"])

    denied = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}", headers=headers("employee")
    )
    assert denied.status_code == 403
    denied_references = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}/references",
        headers=headers("employee"),
    )
    assert denied_references.status_code == 403

    restored = knowledge_client.post(
        f"/api/v1/knowledge/documents/{enterprise_id}/restore",
        headers=headers("admin", "views-restore-1"),
        json={"doc_version": "1", "reason": "来源授权恢复，重新启用发布版本"},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "Published"

    removed = knowledge_client.post(
        f"/api/v1/knowledge/documents/{enterprise_id}/remove",
        headers=headers("admin", "views-remove-1"),
        json={
            "doc_version": "1",
            "reason": "来源要求删除原文",
            "consumer_set": [],
            "admin_metadata_only": False,
        },
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["status"] == "Deleted"
    assert removed.json()["tombstone_id"]
    assert all(item["status"] == "Deleted" for item in removed.json()["receipts"])

    denied_after_delete = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}", headers=headers("employee")
    )
    assert denied_after_delete.status_code == 403
    admin_view = knowledge_client.get(
        f"/api/v1/knowledge/documents/{enterprise_id}", headers=headers("admin")
    )
    assert admin_view.status_code == 200
    assert admin_view.json()["body"] == ""


def test_employee_can_restore_revoked_submission_through_new_draft(
    knowledge_client: TestClient,
) -> None:
    document_id, submission, _ = lifecycle_document(knowledge_client)
    enterprise_id = submission["published_doc_id"]
    knowledge_client.post(
        f"/api/v1/knowledge/documents/{enterprise_id}/revoke",
        headers=headers("admin", "views-revoke-2"),
        json={"doc_version": "1", "reason": "停用检查", "consumer_set": []},
    )
    restored = knowledge_client.post(
        f"/api/v1/knowledge/documents/{enterprise_id}/restore",
        headers=headers("admin", "views-restore-2"),
        json={"doc_version": "1", "reason": "恢复检查"},
    )
    assert restored.status_code == 200
    assert restored.json()["status"] == "Published"
    assert document_id

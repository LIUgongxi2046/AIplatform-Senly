from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from tests.acceptance.FR08.conftest import (
    ENVIRONMENT_ID,
    ORGANIZATION_ID,
    PRINCIPALS,
    headers,
)

BODY = (
    "# 经营日报核心\n\n## 核对顺序\n\n先核对门店、营业日与来源批次。"
    "\n\n## 责任交接\n\n异常事项明确责任岗位与处理期限。"
)
UPDATED_BODY = (
    "# 经营日报核心\n\n## 核对顺序\n\n先核对门店、营业日与来源批次。"
    "\n\n## 责任交接\n\n异常事项明确责任岗位、处理期限与接收人。"
)


def create_document(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/knowledge/documents",
        headers=headers("employee", "create-doc-1"),
        json={
            "scope": "PERSONAL",
            "title": "经营日报人工补录要点",
            "category": "经营复核",
            "body": BODY,
            "folder": "经营分析",
            "tags": ["日报", "跨日退款"],
            "owner_name": "李晓晴",
            "source_name": "经营指标口径",
            "source_version": "v2.4",
            "source_locator": "净额与跨日退款",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_personal_document_lifecycle_publishes_an_enterprise_version(
    knowledge_client: TestClient,
) -> None:
    document = create_document(knowledge_client)
    assert document["status"] == "Draft"
    assert document["doc_version"] == "1"
    assert document["owner_id"] == str(PRINCIPALS["employee"])

    retry = knowledge_client.post(
        "/api/v1/knowledge/documents",
        headers=headers("employee", "create-doc-1"),
        json={
            "scope": "PERSONAL",
            "title": "经营日报人工补录要点",
            "category": "经营复核",
            "body": BODY,
            "folder": "经营分析",
            "tags": ["日报", "跨日退款"],
            "owner_name": "李晓晴",
            "source_name": "经营指标口径",
            "source_version": "v2.4",
            "source_locator": "净额与跨日退款",
        },
    )
    assert retry.status_code == 201
    assert retry.json()["doc_id"] == document["doc_id"]

    updated = knowledge_client.patch(
        f"/api/v1/knowledge/documents/{document['doc_id']}",
        headers=headers("employee", "update-doc-1"),
        json={
            "doc_version": "1",
            "title": "经营日报人工补录要点",
            "category": "经营复核",
            "body": UPDATED_BODY,
            "folder": "经营分析",
            "tags": ["日报", "跨日退款"],
            "source_name": "经营指标口径",
            "source_version": "v2.4",
            "source_locator": "净额与跨日退款",
            "reason": "补充接收人",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["doc_version"] == "2"

    stale = knowledge_client.patch(
        f"/api/v1/knowledge/documents/{document['doc_id']}",
        headers=headers("employee", "update-stale-1"),
        json={
            "doc_version": "1",
            "title": "过期版本",
            "category": "经营复核",
            "body": "# 过期版本",
            "folder": "经营分析",
            "tags": ["日报"],
            "source_name": "经营指标口径",
            "source_version": "v2.4",
            "source_locator": "净额与跨日退款",
            "reason": "过期草稿",
        },
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "KNOWLEDGE_VERSION_CONFLICT"

    conflicts = knowledge_client.get(
        "/api/v1/knowledge/conflicts", headers=headers("employee")
    )
    assert conflicts.status_code == 200
    assert len(conflicts.json()["items"]) == 1
    conflict = conflicts.json()["items"][0]
    assert conflict["base_version"] == "1"
    assert conflict["published_version"] == "2"

    resolved = knowledge_client.post(
        f"/api/v1/knowledge/conflicts/{conflict['conflict_id']}/resolve",
        headers=headers("employee", "resolve-conflict-1"),
        json={"resolution": "DraftKept", "reason": "保留本地修订并继续核对"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "DraftKept"

    submission = knowledge_client.post(
        f"/api/v1/knowledge/documents/{document['doc_id']}/submit",
        headers=headers("employee", "submit-doc-1"),
        json={
            "doc_version": "2",
            "audience": "company",
            "effective_from": "2026-11-01",
            "effective_until": "2027-10-31",
            "purpose": "供运营岗位复用核对方法",
        },
    )
    assert submission.status_code == 202, submission.text
    snapshot = submission.json()
    assert snapshot["status"] == "pending"
    assert snapshot["snapshot_version"] == "1"

    review = knowledge_client.post(
        f"/api/v1/knowledge/submissions/{snapshot['submission_id']}/review",
        headers=headers("reviewer", "review-1"),
        json={
            "snapshot_version": "1",
            "decision": "approve",
            "reason": "核对通过",
            "evidence_refs": ["knowledge-check:1"],
        },
    )
    assert review.status_code == 200, review.text

    queue = knowledge_client.get(
        "/api/v1/knowledge/review-queue", headers=headers("reviewer")
    )
    assert queue.status_code == 200
    queued = [
        item
        for item in queue.json()["items"]
        if item["submission_id"] == snapshot["submission_id"]
    ]
    assert len(queued) == 1
    assert queued[0]["status"] == "approved"

    own_submission = knowledge_client.get(
        f"/api/v1/knowledge/submissions/{snapshot['submission_id']}",
        headers=headers("employee"),
    )
    assert own_submission.status_code == 200
    assert own_submission.json()["status"] == "approved"

    published_doc = own_submission.json()["published_doc_id"]
    assert published_doc is not None
    published = knowledge_client.get(
        f"/api/v1/knowledge/documents/{published_doc}", headers=headers("employee")
    )
    assert published.status_code == 200
    assert published.json()["scope"] == "ENTERPRISE"
    assert published.json()["status"] == "Published"
    assert published.json()["body"].startswith("# 经营日报核心")


def test_employee_cannot_read_another_personal_document(
    knowledge_client: TestClient,
) -> None:
    document = create_document(knowledge_client)
    denied = knowledge_client.get(
        f"/api/v1/knowledge/documents/{document['doc_id']}", headers=headers("reviewer")
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "KNOWLEDGE_ACCESS_DENIED"

    listed = knowledge_client.get(
        "/api/v1/knowledge/documents?mine=true", headers=headers("reviewer")
    )
    assert listed.status_code == 200
    assert listed.json()["items"] == []


def test_import_parse_and_promote_bind_source_version(
    knowledge_client: TestClient,
) -> None:
    created = knowledge_client.post(
        "/api/v1/knowledge/imports",
        headers=headers("employee", "import-1"),
        json={
            "collection": "运营知识资料",
            "source_type": "本地文件",
            "source_ref": "DOC-OPS-202611-NEW",
            "source_version": "v1.0",
            "owner_label": "周敏",
            "organization_scope": "广东运营中心",
            "license": "企业内部使用",
            "region": "华南一区",
            "file_name": "门店运营手册.md",
            "media_type": "text/markdown",
            "content": "# 门店运营手册\n\n责任人：周敏\n\n## 日报复核\n\n经营日报由运营主管复核。",
        },
    )
    assert created.status_code == 201, created.text
    record = created.json()
    assert record["file_name"] == "门店运营手册.md"
    assert record["content"].startswith("# 门店运营手册")

    duplicate = knowledge_client.post(
        "/api/v1/knowledge/imports",
        headers=headers("employee", "import-duplicate-1"),
        json={
            "collection": "运营知识资料",
            "source_type": "本地文件",
            "source_ref": "DOC-OPS-202611-NEW",
            "source_version": "v1.0",
            "owner_label": "周敏",
            "organization_scope": "广东运营中心",
            "license": "企业内部使用",
            "region": "华南一区",
            "file_name": "门店运营手册.md",
            "media_type": "text/markdown",
            "content": "# 门店运营手册",
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "KNOWLEDGE_IMPORT_DUPLICATE"

    parsed = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/parse",
        headers=headers("employee", "parse-1"),
        json={"parser": "Markdown 标题与文本段"},
    )
    assert parsed.status_code == 202, parsed.text
    assert parsed.json()["status"] == "Ready"
    extracted_fields = parsed.json()["fields"]
    assert extracted_fields == [
        {
            "field": "责任人",
            "original_locator": "第 3 行",
            "extracted_value": "周敏",
            "reviewed_value": "周敏",
            "basis": "原文一致",
        }
    ]

    retry = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/parse",
        headers=headers("employee", "parse-1"),
        json={"parser": "Markdown 标题与文本段"},
    )
    assert retry.status_code == 202
    assert retry.json()["task_id"] == parsed.json()["task_id"]

    reviewed = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/extraction",
        headers=headers("employee", "review-extraction-1"),
        json={
            "fields": [
                {
                    "field": "责任人",
                    "original_locator": "第 3 行",
                    "extracted_value": "周敏",
                    "reviewed_value": "周敏",
                    "basis": "原文一致",
                }
            ],
            "confirmed": True,
        },
    )
    assert reviewed.status_code == 200, reviewed.text

    promoted = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/document",
        headers=headers("employee", "promote-1"),
        json={"scope": "PERSONAL", "folder": "运营手册"},
    )
    assert promoted.status_code == 201, promoted.text
    doc = promoted.json()
    assert doc["source_import_id"] == record["import_id"]
    assert doc["source_version"] == "v1.0"
    assert doc["parse_state"] == "Ready"

    linked = knowledge_client.get(
        f"/api/v1/knowledge/imports/{record['import_id']}", headers=headers("employee")
    )
    assert linked.status_code == 200
    assert linked.json()["status"] == "Linked"


def test_publish_requires_valid_source_and_permissions(
    knowledge_client: TestClient, knowledge_engine: Engine
) -> None:
    document = create_document(knowledge_client)
    submitted = knowledge_client.post(
        f"/api/v1/knowledge/documents/{document['doc_id']}/submit",
        headers=headers("employee", "submit-missing-1"),
        json={
            "doc_version": "1",
            "audience": "company",
            "effective_from": "2026-11-01",
            "effective_until": "2027-10-31",
            "purpose": "供运营岗位复用",
        },
    )
    assert submitted.status_code == 202, submitted.text
    submission = submitted.json()

    permissions = knowledge_client.post(
        f"/api/v1/knowledge/documents/{document['doc_id']}/permissions",
        headers=headers("admin", "permissions-1"),
        json={
            "doc_version": "1",
            "organization_scope": "广东运营中心",
            "allowed_roles": "",
            "source_file": "经营指标口径.md",
            "license": "企业内部使用",
            "valid_from": "2026-11-01T00:00:00Z",
            "valid_until": "2027-10-31T00:00:00Z",
            "search_enabled": True,
            "download_enabled": True,
        },
    )
    assert permissions.status_code == 422
    assert permissions.json()["code"] == "KNOWLEDGE_INPUT_INVALID"

    with knowledge_engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(ENVIRONMENT_ID),
                "organization": str(ORGANIZATION_ID),
            },
        )
        connection.execute(
            text(
                "UPDATE knowledge.document SET allowed_roles='' WHERE "
                "environment_id=:environment AND organization_id=:organization AND doc_id=:doc"
            ),
            {
                "environment": ENVIRONMENT_ID,
                "organization": ORGANIZATION_ID,
                "doc": UUID(document["doc_id"]),
            },
        )

    blocked = knowledge_client.post(
        f"/api/v1/knowledge/submissions/{submission['submission_id']}/review",
        headers=headers("reviewer", "review-missing-1"),
        json={
            "snapshot_version": "1",
            "decision": "approve",
            "reason": "核对通过",
            "evidence_refs": ["knowledge-check:1"],
        },
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "KNOWLEDGE_PUBLISH_BLOCKED"


def test_invalid_import_file_is_rejected(knowledge_client: TestClient) -> None:
    response = knowledge_client.post(
        "/api/v1/knowledge/imports",
        headers=headers("employee", "import-bad-1"),
        json={
            "collection": "运营知识资料",
            "source_type": "本地文件",
            "source_ref": "DOC-BAD-1",
            "source_version": "v1.0",
            "owner_label": "周敏",
            "organization_scope": "广东运营中心",
            "license": "企业内部使用",
            "region": "华南一区",
            "file_name": "损坏.pdf",
            "media_type": "application/pdf",
            "content_base64": "bm90LWEtcGRm",
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "KNOWLEDGE_IMPORT_FORMAT_INVALID"

    unsupported = knowledge_client.post(
        "/api/v1/knowledge/imports",
        headers=headers("employee", "import-bad-2"),
        json={
            "collection": "运营知识资料",
            "source_type": "本地文件",
            "source_ref": "DOC-BAD-2",
            "source_version": "v1.0",
            "owner_label": "周敏",
            "organization_scope": "广东运营中心",
            "license": "企业内部使用",
            "region": "华南一区",
            "file_name": "脚本.exe",
            "media_type": "application/octet-stream",
            "content_base64": "YWJj",
        },
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["code"] == "KNOWLEDGE_IMPORT_FORMAT_UNSUPPORTED"


def test_document_id_is_uuid(knowledge_client: TestClient) -> None:
    document = create_document(knowledge_client)
    assert UUID(document["doc_id"])

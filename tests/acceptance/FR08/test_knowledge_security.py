from starlette.testclient import TestClient

from tests.acceptance.FR08.conftest import headers


def test_missing_idempotency_key_is_rejected(knowledge_client: TestClient) -> None:
    response = knowledge_client.post(
        "/api/v1/knowledge/documents",
        headers={"X-Senly-Test-Identity": "employee"},
        json={
            "scope": "PERSONAL",
            "title": "缺少幂等键",
            "category": "岗位协作",
            "body": "# 缺少幂等键",
        },
    )
    assert response.status_code == 422


def test_same_key_with_different_body_is_a_conflict(knowledge_client: TestClient) -> None:
    first = knowledge_client.post(
        "/api/v1/knowledge/documents",
        headers=headers("employee", "security-create-1"),
        json={
            "scope": "PERSONAL",
            "title": "幂等键核对",
            "category": "岗位协作",
            "body": "# 幂等键核对\n\n正文一。",
        },
    )
    assert first.status_code == 201
    second = knowledge_client.post(
        "/api/v1/knowledge/documents",
        headers=headers("employee", "security-create-1"),
        json={
            "scope": "PERSONAL",
            "title": "幂等键核对",
            "category": "岗位协作",
            "body": "# 幂等键核对\n\n正文二。",
        },
    )
    assert second.status_code == 409
    assert second.json()["code"] == "KNOWLEDGE_IDEMPOTENCY_CONFLICT"


def test_invalid_cursor_reports_expiry(knowledge_client: TestClient) -> None:
    response = knowledge_client.get(
        "/api/v1/knowledge/documents?cursor=not-a-cursor", headers=headers("employee")
    )
    assert response.status_code == 410
    assert response.json()["code"] == "KNOWLEDGE_CURSOR_EXPIRED"


def test_employee_cannot_publish_or_review_without_capability(
    knowledge_client: TestClient,
) -> None:
    created = knowledge_client.post(
        "/api/v1/knowledge/documents",
        headers=headers("employee", "security-doc-1"),
        json={
            "scope": "PERSONAL",
            "title": "权限核对",
            "category": "岗位协作",
            "body": "# 权限核对",
        },
    )
    assert created.status_code == 201
    document = created.json()

    denied_permissions = knowledge_client.post(
        f"/api/v1/knowledge/documents/{document['doc_id']}/permissions",
        headers=headers("employee", "security-permissions-1"),
        json={
            "doc_version": "1",
            "organization_scope": "广东运营中心",
            "allowed_roles": "运营岗位",
            "source_file": "权限核对.md",
            "license": "企业内部使用",
            "valid_from": None,
            "valid_until": None,
            "search_enabled": True,
            "download_enabled": True,
        },
    )
    assert denied_permissions.status_code == 403
    assert denied_permissions.json()["code"] == "KNOWLEDGE_DENIED"

    denied_queue = knowledge_client.get(
        "/api/v1/knowledge/review-queue", headers=headers("employee")
    )
    assert denied_queue.status_code == 403
    assert denied_queue.json()["code"] == "KNOWLEDGE_DENIED"

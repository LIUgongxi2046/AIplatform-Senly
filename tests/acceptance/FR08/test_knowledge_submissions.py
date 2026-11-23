from typing import Any

from starlette.testclient import TestClient

from tests.acceptance.FR08.conftest import headers


def create_submitted(
    client: TestClient,
    suffix: str,
    identity: str = "employee",
    *,
    tags: tuple[str, ...] = ("活动", "资料"),
) -> tuple[str, dict[str, Any]]:
    created = client.post(
        "/api/v1/knowledge/documents",
        headers=headers(identity, f"sub-create-{suffix}"),
        json={
            "scope": "PERSONAL",
            "title": f"区域活动资料清单 {suffix}",
            "category": "活动复盘",
            "body": (
                f"# 区域活动资料清单 {suffix}\n\n## 范围\n\n"
                "广州区域门店的活动资料整理。\n\n## 待补充\n\n两家门店签收信息。"
            ),
            "folder": "活动复盘",
            "tags": tags,
            "owner_name": "李晓晴" if identity == "employee" else "陈嘉宁",
            "source_name": "会员日活动复盘模板",
            "source_version": "v2.0",
            "source_locator": "活动资料范围",
        },
    )
    assert created.status_code == 201, created.text
    document = created.json()
    submitted = client.post(
        f"/api/v1/knowledge/documents/{document['doc_id']}/submit",
        headers=headers(identity, f"sub-submit-{suffix}"),
        json={
            "doc_version": "1",
            "audience": "business",
            "effective_from": "2026-11-01",
            "effective_until": "2027-10-31",
            "purpose": "供业务岗位复用活动资料清单",
        },
    )
    assert submitted.status_code == 202, submitted.text
    return document["doc_id"], submitted.json()


def test_mine_and_review_queue_keep_submission_versions_separate(
    knowledge_client: TestClient,
) -> None:
    document_id, submission = create_submitted(knowledge_client, "queue")

    mine = knowledge_client.get(
        "/api/v1/knowledge/submissions?status=pending", headers=headers("employee")
    )
    assert mine.status_code == 200
    assert [item["submission_id"] for item in mine.json()["items"]] == [
        submission["submission_id"]
    ]
    assert mine.json()["summary"]["pending"] == 1

    reviewer_mine = knowledge_client.get(
        "/api/v1/knowledge/submissions", headers=headers("reviewer")
    )
    assert reviewer_mine.status_code == 200
    assert reviewer_mine.json()["items"] == []

    queue = knowledge_client.get(
        "/api/v1/knowledge/review-queue?status=pending", headers=headers("reviewer")
    )
    assert queue.status_code == 200
    assert len(queue.json()["items"]) == 1
    assert queue.json()["items"][0]["snapshot_version"] == "1"

    detail = knowledge_client.get(
        f"/api/v1/knowledge/review-queue/{submission['submission_id']}",
        headers=headers("reviewer"),
    )
    assert detail.status_code == 200
    assert detail.json()["body"].startswith("# 区域活动资料清单")

    denied = knowledge_client.get(
        f"/api/v1/knowledge/submissions/{submission['submission_id']}",
        headers=headers("reviewer"),
    )
    assert denied.status_code == 403

    returned = knowledge_client.post(
        f"/api/v1/knowledge/submissions/{submission['submission_id']}/review",
        headers=headers("reviewer", "sub-review-return-1"),
        json={
            "snapshot_version": "1",
            "decision": "return",
            "reason": "请补充两家门店的签收信息与原工单编号",
            "evidence_refs": ["knowledge-check:return-1"],
        },
    )
    assert returned.status_code == 200, returned.text
    assert returned.json()["status"] == "returned"
    assert returned.json()["review_reason"].startswith("请补充")

    document = knowledge_client.get(
        f"/api/v1/knowledge/documents/{document_id}", headers=headers("employee")
    )
    assert document.status_code == 200
    assert document.json()["status"] == "Rejected"
    assert document.json()["can_edit"] is True

    again = knowledge_client.post(
        f"/api/v1/knowledge/submissions/{submission['submission_id']}/review",
        headers=headers("reviewer", "sub-review-return-2"),
        json={
            "snapshot_version": "1",
            "decision": "approve",
            "reason": "重复审核",
            "evidence_refs": ["knowledge-check:return-2"],
        },
    )
    assert again.status_code == 409
    assert again.json()["code"] == "KNOWLEDGE_SUBMISSION_HANDLED"


def test_submission_pages_keep_the_original_read_boundary(knowledge_client: TestClient) -> None:
    _, older = create_submitted(knowledge_client, "pagination-first")
    _, newer = create_submitted(knowledge_client, "pagination-second")
    path = "/api/v1/knowledge/submissions"
    filters = {"status": "pending", "query": "pagination-", "limit": 1}
    first = knowledge_client.get(path, params=filters, headers=headers("employee"))
    assert first.status_code == 200, first.text
    preview = first.json()
    assert preview["total_count"] == "2"
    assert [item["submission_id"] for item in preview["items"]] == [newer["submission_id"]]
    assert preview["next_cursor"]

    _, added = create_submitted(knowledge_client, "pagination-third")
    continuation = {**filters, "cursor": preview["next_cursor"]}
    second = knowledge_client.get(path, params=continuation, headers=headers("employee"))
    assert second.status_code == 200, second.text
    page = second.json()
    assert [item["submission_id"] for item in page["items"]] == [older["submission_id"]]
    assert page["total_count"] == "2" and page["summary"]["pending"] == 2
    assert page["as_of"] == preview["as_of"] and page["next_cursor"] is None
    invalid = knowledge_client.get(
        path, params={**filters, "cursor": "invalid"}, headers=headers("employee")
    )
    assert invalid.status_code == 410
    denied = knowledge_client.get(
        path, params={**continuation, "status": "approved"}, headers=headers("employee")
    )
    assert denied.status_code == 403
    queue_path = "/api/v1/knowledge/review-queue"
    denied = knowledge_client.get(queue_path, params=continuation, headers=headers("reviewer"))
    assert denied.status_code == 403
    queue = knowledge_client.get(queue_path, params=filters, headers=headers("reviewer"))
    assert queue.status_code == 200, queue.text
    assert queue.json()["items"][0]["submission_id"] == added["submission_id"]
    assert queue.json()["total_count"] == "3"


def test_submitter_can_withdraw_pending_submission(
    knowledge_client: TestClient,
) -> None:
    document_id, submission = create_submitted(knowledge_client, "withdraw")

    withdrawn = knowledge_client.post(
        f"/api/v1/knowledge/submissions/{submission['submission_id']}/withdraw",
        headers=headers("employee", "sub-withdraw-1"),
        json={"snapshot_version": "1", "reason": "两家门店资料尚未齐备"},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["status"] == "withdrawn"

    document = knowledge_client.get(
        f"/api/v1/knowledge/documents/{document_id}", headers=headers("employee")
    )
    assert document.json()["status"] == "Draft"

    repeat = knowledge_client.post(
        f"/api/v1/knowledge/submissions/{submission['submission_id']}/withdraw",
        headers=headers("employee", "sub-withdraw-2"),
        json={"snapshot_version": "1", "reason": "再次撤回"},
    )
    assert repeat.status_code == 409
    assert repeat.json()["code"] == "KNOWLEDGE_SUBMISSION_HANDLED"


def test_submission_search_matches_original_number_and_tags(knowledge_client: TestClient) -> None:
    _, requested = create_submitted(knowledge_client, "search-target", tags=("华南试点_A",))
    create_submitted(knowledge_client, "search-other", tags=("华南试点BA",))
    endpoint = "/api/v1/knowledge/submissions"
    for query in (requested["submission_id"], "华南试点_A"):
        result = knowledge_client.get(
            endpoint, params={"query": query}, headers=headers("employee")
        )
        assert result.status_code == 200, result.text
        body = result.json()
        assert body["total_count"] == "1"
        assert [item["submission_id"] for item in body["items"]] == [requested["submission_id"]]


def test_submitter_cannot_review_own_submission(knowledge_client: TestClient) -> None:
    _, submission = create_submitted(knowledge_client, "self", "admin")
    denied = knowledge_client.post(
        f"/api/v1/knowledge/submissions/{submission['submission_id']}/review",
        headers=headers("admin", "sub-self-review-1"),
        json={
            "snapshot_version": "1",
            "decision": "approve",
            "reason": "自己审核",
            "evidence_refs": ["knowledge-check:self-1"],
        },
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "KNOWLEDGE_SELF_REVIEW"


def test_status_filter_and_resubmission_produce_new_snapshot(
    knowledge_client: TestClient,
) -> None:
    document_id, first = create_submitted(knowledge_client, "resubmit")
    returned = knowledge_client.post(
        f"/api/v1/knowledge/submissions/{first['submission_id']}/review",
        headers=headers("reviewer", "sub-review-resubmit-1"),
        json={
            "snapshot_version": "1",
            "decision": "return",
            "reason": "补充门店签收信息",
            "evidence_refs": ["knowledge-check:resubmit-1"],
        },
    )
    assert returned.status_code == 200

    updated = knowledge_client.patch(
        f"/api/v1/knowledge/documents/{document_id}",
        headers=headers("employee", "sub-update-resubmit-1"),
        json={
            "doc_version": "1",
            "title": "区域活动资料清单 resubmit",
            "category": "活动复盘",
            "body": (
                "# 区域活动资料清单 resubmit\n\n## 范围\n\n"
                "广州区域门店的活动资料整理。\n\n## 补充\n\n两家门店签收信息已补齐。"
            ),
            "folder": "活动复盘",
            "tags": ["活动", "资料"],
            "source_name": "会员日活动复盘模板",
            "source_version": "v2.0",
            "source_locator": "活动资料范围",
            "reason": "补充门店签收信息",
        },
    )
    assert updated.status_code == 200, updated.text
    second = knowledge_client.post(
        f"/api/v1/knowledge/documents/{document_id}/submit",
        headers=headers("employee", "sub-submit-resubmit-2"),
        json={
            "doc_version": "2",
            "audience": "business",
            "effective_from": "2026-11-01",
            "effective_until": "2027-10-31",
            "purpose": "补充后重新提交",
        },
    )
    assert second.status_code == 202, second.text
    assert second.json()["snapshot_version"] == "2"
    assert second.json()["doc_version"] == "2"

    filtered = knowledge_client.get(
        "/api/v1/knowledge/submissions?status=returned", headers=headers("employee")
    )
    assert filtered.status_code == 200
    assert [item["submission_id"] for item in filtered.json()["items"]] == [
        first["submission_id"]
    ]

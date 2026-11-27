from uuid import UUID

from tests.acceptance.FR01.conftest import Fr01Environment


def test_retrieval_test_returns_current_source_and_multi_round_trace(
    fr01: Fr01Environment,
) -> None:
    sources = fr01.client.get(
        "/api/v1/conversation/sources", headers=fr01.headers()
    )
    assert sources.status_code == 200, sources.text
    assert [item["doc_id"] for item in sources.json()["items"]] == [
        str(fr01.document_id)
    ]
    assert sources.json()["items"][0]["published_version"] == "2"

    first_headers = fr01.headers()
    first_body = {
        "query": "经营日报由谁复核",
        "top_k": 5,
        "document_id": str(fr01.document_id),
    }
    first = fr01.client.post(
        "/api/v1/conversation/retrievals",
        json=first_body,
        headers=first_headers,
    )
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "Completed"
    assert first.json()["results"][0]["locator_label"] == "第三章 · 经营日报 · 第 12—14 行"
    repeated = fr01.client.post(
        "/api/v1/conversation/retrievals",
        json=first_body,
        headers=first_headers,
    )
    assert repeated.status_code == 201
    assert repeated.json() == first.json()

    second = fr01.client.post(
        "/api/v1/conversation/retrievals",
        json={
            "query": "资料版本与适用范围",
            "top_k": 3,
            "document_id": str(fr01.document_id),
        },
        headers=fr01.headers(),
    )
    assert second.status_code == 201, second.text
    assert second.json()["top_k"] == 3

    page = fr01.client.get(
        "/api/v1/conversation/retrievals",
        params={"document_id": str(fr01.document_id), "limit": 10},
        headers=fr01.headers(),
    )
    assert page.status_code == 200, page.text
    items = page.json()["items"]
    assert len(items) == 2
    assert {item["retrieval_id"] for item in items} == {
        first.json()["retrieval_id"],
        second.json()["retrieval_id"],
    }
    assert all(
        item["profile_version"] == "knowledge-lexical-v1" for item in items
    )
    assert all(
        [step["name"] for step in item["steps"]][:3]
        == ["问题归一化", "授权范围过滤", "词法召回与排序"]
        for item in items
    )


def test_retrieval_rejects_wrong_version_and_reports_search_entry(
    fr01: Fr01Environment,
) -> None:
    mismatched = fr01.client.post(
        "/api/v1/conversation/retrievals",
        json={
            "query": "经营日报由谁复核",
            "top_k": 5,
            "document_id": str(fr01.document_id),
            "doc_version": "1",
        },
        headers=fr01.headers(),
    )
    assert mismatched.status_code == 409, mismatched.text
    assert mismatched.json()["code"] == "CONVERSATION_VERSION_CONFLICT"
    search = fr01.client.get(
        "/api/v1/conversation/search?q=经营日报",
        headers=fr01.headers(),
    )
    assert search.status_code == 200, search.text
    knowledge = [
        item for item in search.json()["items"] if item["kind"] == "Knowledge"
    ]
    assert len(knowledge) == 1
    assert knowledge[0]["object_id"] == str(fr01.document_id)
    assert knowledge[0]["href"] == f"/K10?document={fr01.document_id}"


def test_retrieval_cursor_is_stable_for_current_scope(
    fr01: Fr01Environment,
) -> None:
    ids: list[UUID] = []
    for question in ("经营日报", "责任期限", "门店记录"):
        response = fr01.client.post(
            "/api/v1/conversation/retrievals",
            json={
                "query": question,
                "top_k": 3,
                "document_id": str(fr01.document_id),
            },
            headers=fr01.headers(),
        )
        assert response.status_code == 201, response.text
        ids.append(UUID(response.json()["retrieval_id"]))
    first = fr01.client.get(
        "/api/v1/conversation/retrievals?limit=2",
        headers=fr01.headers(),
    )
    assert first.status_code == 200, first.text
    assert first.json()["next_cursor"] is not None
    second = fr01.client.get(
        "/api/v1/conversation/retrievals",
        params={"limit": 2, "cursor": first.json()["next_cursor"]},
        headers=fr01.headers(),
    )
    assert second.status_code == 200, second.text
    assert len(first.json()["items"]) == 2
    assert len(second.json()["items"]) == 1
    assert {UUID(item["retrieval_id"]) for item in first.json()["items"]}.union(
        UUID(item["retrieval_id"]) for item in second.json()["items"]
    ) == set(ids)

from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import uuid4

from sqlalchemy import text

from tests.acceptance.FR01.conftest import Fr01Environment
from tests.acceptance.FR01.test_conversation_turn import create_thread


def create_turn(fr01: Fr01Environment) -> dict[str, Any]:
    thread = create_thread(fr01)
    response = fr01.client.post(
        f"/api/v1/conversation/threads/{thread['thread_id']}/turns",
        json={
            "question": "门店经营日报需要由谁复核？",
            "capability": "知识查询",
            "top_k": 5,
            "document_id": str(fr01.document_id),
        },
        headers=fr01.headers(),
    )
    assert response.status_code == 201, response.text
    return cast(dict[str, Any], response.json())


def test_revoked_and_expired_sources_block_body_and_download_without_cache(
    fr01: Fr01Environment,
) -> None:
    turn = create_turn(fr01)
    citation = turn["assistant_message"]["citations"][0]
    reference_id = citation["reference_id"]
    endpoint = f"/api/v1/conversation/references/{reference_id}"
    assert fr01.client.get(endpoint, headers=fr01.headers()).status_code == 200

    with fr01.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE knowledge.document SET status='Revoked',updated_at=:now "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND doc_id=:doc"
            ),
            {
                "now": datetime.now(UTC),
                "environment": fr01.environment.identity.environment_id,
                "organization": fr01.environment.identity.memberships[0].organization_id,
                "doc": fr01.document_id,
            },
        )
    revoked = fr01.client.get(endpoint, headers=fr01.headers())
    assert revoked.status_code == 410, revoked.text
    assert revoked.json()["code"] == "CONVERSATION_REFERENCE_REVOKED"
    download = fr01.client.get(endpoint + "/download", headers=fr01.headers())
    assert download.status_code == 410

    with fr01.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE knowledge.document SET status='Published',updated_at=:now "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND doc_id=:doc"
            ),
            {
                "now": datetime.now(UTC),
                "environment": fr01.environment.identity.environment_id,
                "organization": fr01.environment.identity.memberships[0].organization_id,
                "doc": fr01.document_id,
            },
        )
    restored = fr01.client.get(endpoint, headers=fr01.headers())
    assert restored.status_code == 200, restored.text
    assert "运营主管" in restored.json()["body"]

    with fr01.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE knowledge.document SET valid_until=:until,updated_at=:now "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND doc_id=:doc"
            ),
            {
                "until": datetime.now(UTC) - timedelta(seconds=1),
                "now": datetime.now(UTC),
                "environment": fr01.environment.identity.environment_id,
                "organization": fr01.environment.identity.memberships[0].organization_id,
                "doc": fr01.document_id,
            },
        )
    expired = fr01.client.get(endpoint, headers=fr01.headers())
    assert expired.status_code == 410, expired.text
    assert expired.json()["code"] == "CONVERSATION_REFERENCE_EXPIRED"


def test_body_and_download_recheck_independent_current_permissions(
    fr01: Fr01Environment,
) -> None:
    turn = create_turn(fr01)
    citation = turn["assistant_message"]["citations"][0]
    endpoint = f"/api/v1/conversation/references/{citation['reference_id']}"
    assert fr01.client.get(endpoint, headers=fr01.headers()).status_code == 200
    assert (
        fr01.client.get(endpoint + "/download", headers=fr01.headers()).status_code
        == 200
    )

    current = fr01.environment.identity
    without_download = tuple(
        grant
        for grant in current.grants
        if not (
            grant.resource_id == fr01.document_id
            and grant.action == "knowledge.download"
        )
    )
    updated = current.model_copy(
        update={
            "grants": without_download,
            "policy_version": str(int(current.policy_version) + 1),
        }
    )
    fr01.environment.store.put_identity(updated)
    fr01.environment.identity = updated
    assert fr01.client.get(endpoint, headers=fr01.headers()).status_code == 200
    denied_download = fr01.client.get(endpoint + "/download", headers=fr01.headers())
    assert denied_download.status_code == 403
    assert denied_download.json()["code"] == "RESOURCE_ACCESS_DENIED"

    current = fr01.environment.identity
    without_read = tuple(
        grant
        for grant in current.grants
        if not (
            grant.resource_id == fr01.document_id and grant.action == "knowledge.read"
        )
    )
    updated = current.model_copy(
        update={
            "grants": without_read,
            "policy_version": str(int(current.policy_version) + 1),
        }
    )
    fr01.environment.store.put_identity(updated)
    fr01.environment.identity = updated
    denied_read = fr01.client.get(endpoint, headers=fr01.headers())
    assert denied_read.status_code == 403, denied_read.text
    assert denied_read.json()["code"] == "RESOURCE_ACCESS_DENIED"


def test_reference_scope_and_unknown_identifiers_do_not_leak_content(
    fr01: Fr01Environment,
) -> None:
    missing = fr01.client.get(
        f"/api/v1/conversation/references/{uuid4()}", headers=fr01.headers()
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "CONVERSATION_REFERENCE_UNAVAILABLE"
    assert "运营主管" not in missing.text

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text

from tests.acceptance.FR01.conftest import Fr01Environment
from tests.acceptance.FR01.test_conversation_turn import create_thread


def test_waiting_retrieval_can_be_cancelled_and_terminal_state_is_final(
    fr01: Fr01Environment,
) -> None:
    retrieval_id = uuid4()
    with fr01.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO conversation.retrieval(environment_id,organization_id,"
                "retrieval_id,thread_id,principal_id,question,status,answer,evidence_sufficient,"
                "top_k,document_id,requested_version,profile_version,citations,results,steps,"
                "created_at,completed_at,version) VALUES "
                "(:environment,:organization,:retrieval,NULL,:principal,:question,'Waiting',NULL,"
                "false,5,NULL,NULL,'knowledge-lexical-v1','[]','[]','[]',:now,NULL,1)"
            ),
            {
                "environment": fr01.environment.identity.environment_id,
                "organization": fr01.environment.identity.memberships[0].organization_id,
                "retrieval": retrieval_id,
                "principal": fr01.environment.identity.principal.principal_id,
                "question": "等待中的检索",
                "now": datetime.now(UTC),
            },
        )
    endpoint = f"/api/v1/conversation/retrievals/{retrieval_id}/cancel"
    cancelled = fr01.client.post(
        endpoint,
        json={"reason": "员工取消当前检索"},
        headers=fr01.headers(),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "Cancelled"
    assert cancelled.json()["version"] == "2"
    assert cancelled.json()["steps"][-1]["name"] == "取消检索"
    repeated = fr01.client.post(
        endpoint,
        json={"reason": "员工取消当前检索"},
        headers=fr01.headers(),
    )
    assert repeated.status_code == 409
    assert repeated.json()["code"] == "CONVERSATION_RETRIEVAL_TERMINAL"
    with fr01.engine.connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM governance.audit_event "
                    "WHERE event_type='conversation.retrieval.cancelled'"
                )
            )
            == 1
        )


def test_thread_records_are_scoped_to_current_principal_and_current_grant(
    fr01: Fr01Environment,
) -> None:
    thread = create_thread(fr01)
    denied = fr01.client.get(
        f"/api/v1/conversation/threads/{thread['thread_id']}",
        headers=fr01.receiver_headers(),
    )
    assert denied.status_code == 404

    current = fr01.environment.identity
    without_read = tuple(
        grant
        for grant in current.grants
        if not (
            grant.resource_id == current.memberships[0].organization_id
            and grant.action == "conversation.read"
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
    forbidden = fr01.client.get(
        "/api/v1/conversation/threads", headers=fr01.headers()
    )
    assert forbidden.status_code == 403, forbidden.text
    assert forbidden.json()["code"] == "RESOURCE_ACCESS_DENIED"


def test_unknown_retrieval_and_handoff_identifiers_return_non_disclosing_errors(
    fr01: Fr01Environment,
) -> None:
    unknown: UUID = uuid4()
    for path in (
        f"/api/v1/conversation/retrievals/{unknown}",
        f"/api/v1/conversation/handoffs/{unknown}",
    ):
        response = fr01.client.get(path, headers=fr01.headers())
        assert response.status_code == 404
        assert "运营主管" not in response.text

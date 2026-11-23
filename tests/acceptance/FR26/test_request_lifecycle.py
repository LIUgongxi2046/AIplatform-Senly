from uuid import uuid4

from tests.acceptance.FR26.support import (
    EMPLOYEE,
    MANAGER,
    OTHER,
    OpportunityEnvironment,
    request_payload,
)

GRANTS = {"service_request.read", "service_request.write"}


def test_request_draft_submit_supplement_and_duplicate_request(
    opportunity_environment: OpportunityEnvironment,
) -> None:
    environment = opportunity_environment
    create = environment.client.post(
        "/api/v1/opportunities/requests",
        json=request_payload(intent="draft"),
        headers=environment.headers(EMPLOYEE, GRANTS, key="create-draft"),
    )
    assert create.status_code == 201, create.text
    created = create.json()
    assert created["status"] == "Draft"
    assert created["owner_id"] == str(EMPLOYEE)
    assert created["can_supplement"] is True
    assert len(created["versions"]) == 1
    assert created["versions"][0]["revision"] == "1"
    assert created["versions"][0]["status"] == "Draft"
    request_id = created["request_id"]

    replay = environment.client.post(
        "/api/v1/opportunities/requests",
        json=request_payload(intent="draft"),
        headers=environment.headers(EMPLOYEE, GRANTS, key="create-draft"),
    )
    assert replay.status_code == 201
    assert replay.json()["request_id"] == request_id
    assert environment.count_audit("createServiceRequest") == 1

    conflict = environment.client.post(
        "/api/v1/opportunities/requests",
        json=request_payload(intent="draft", title="其他需求"),
        headers=environment.headers(EMPLOYEE, GRANTS, key="create-draft"),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    supplement = environment.client.patch(
        f"/api/v1/opportunities/requests/{request_id}",
        json={
            "title": "会员拆单物流解释",
            "system": "CRM 工单侧栏",
            "scope": "线上订单客服组",
            "goal": "区分订单、包裹与待回执状态。",
            "acceptance": "已补充 5 份跨仓拆单样例和渠道回复确认人。",
            "due_date": "2026-11-12",
            "attachments": ["验收样例说明-v1.0.md"],
            "intent": "submit",
        },
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="supplement", version=created["version"]
        ),
    )
    assert supplement.status_code == 200, supplement.text
    assert supplement.json()["status"] == "Evaluating"
    assert supplement.json()["version"] == "2"
    assert [item["revision"] for item in supplement.json()["versions"]] == ["1", "2"]

    stale = environment.client.patch(
        f"/api/v1/opportunities/requests/{request_id}",
        json={
            "title": "会员拆单物流解释",
            "system": "CRM 工单侧栏",
            "scope": "线上订单客服组",
            "goal": "重复提交旧版本。",
            "acceptance": "重复提交旧版本。",
            "due_date": "2026-11-12",
            "attachments": [],
            "intent": "submit",
        },
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="stale-supplement", version=created["version"]
        ),
    )
    assert stale.status_code == 412
    assert stale.json()["code"] == "SERVICE_REQUEST_VERSION_CONFLICT"

    recovered = environment.client.patch(
        f"/api/v1/opportunities/requests/{request_id}",
        json={
            "title": "会员拆单物流解释",
            "system": "CRM 工单侧栏",
            "scope": "线上订单客服组",
            "goal": "读取当前版本后重新提交。",
            "acceptance": "已补充样例。",
            "due_date": "2026-11-12",
            "attachments": [],
            "intent": "submit",
        },
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="recovered", version="2"
        ),
    )
    assert recovered.status_code == 200
    assert recovered.json()["version"] == "3"


def test_management_transition_and_acceptance_return_and_cancel(
    opportunity_environment: OpportunityEnvironment,
) -> None:
    environment = opportunity_environment
    created = environment.client.post(
        "/api/v1/opportunities/requests",
        json=request_payload(),
        headers=environment.headers(EMPLOYEE, GRANTS, key="create"),
    ).json()
    request_id = created["request_id"]
    manager_grants = {"service_request.manage"}

    no_assignee = environment.client.post(
        f"/api/v1/opportunities/requests/{request_id}/transition",
        json={"status": "Developing", "note": "进入开发"},
        headers=environment.headers(
            MANAGER, manager_grants, key="no-assignee", version=created["version"]
        ),
    )
    assert no_assignee.status_code == 422
    assert no_assignee.json()["code"] == "SERVICE_REQUEST_ASSIGNEE_REQUIRED"

    developing = environment.client.post(
        f"/api/v1/opportunities/requests/{request_id}/transition",
        json={
            "status": "Developing",
            "assignee_id": str(MANAGER),
            "note": "已分配处理人",
        },
        headers=environment.headers(
            MANAGER, manager_grants, key="developing", version=created["version"]
        ),
    )
    assert developing.status_code == 200, developing.text
    assert developing.json()["status"] == "Developing"

    delivered = environment.client.post(
        f"/api/v1/opportunities/requests/{request_id}/transition",
        json={"status": "AwaitingAcceptance", "note": "交付待验收"},
        headers=environment.headers(
            MANAGER, manager_grants, key="delivered", version="2"
        ),
    )
    assert delivered.status_code == 200
    assert delivered.json()["can_accept"] is True

    incomplete = environment.client.post(
        f"/api/v1/opportunities/requests/{request_id}/acceptance",
        json={"decision": "accept", "note": "验收通过", "criteria": [True, False, True, True]},
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="incomplete", version="3"
        ),
    )
    assert incomplete.status_code == 422
    assert incomplete.json()["code"] == "SERVICE_REQUEST_CRITERIA_INCOMPLETE"

    returned = environment.client.post(
        f"/api/v1/opportunities/requests/{request_id}/acceptance",
        json={
            "decision": "return",
            "note": "跨仓拆单样例不足",
            "criteria": [True, False, True, True],
        },
        headers=environment.headers(EMPLOYEE, GRANTS, key="return", version="3"),
    )
    assert returned.status_code == 200, returned.text
    assert returned.json()["status"] == "Developing"

    cancelled = environment.client.post(
        f"/api/v1/opportunities/requests/{request_id}/cancel",
        json={"reason": "业务流程调整"},
        headers=environment.headers(EMPLOYEE, GRANTS, key="cancel", version="4"),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "Cancelled"
    assert cancelled.json()["can_cancel"] is False

    repeat = environment.client.post(
        f"/api/v1/opportunities/requests/{request_id}/cancel",
        json={"reason": "业务流程调整"},
        headers=environment.headers(EMPLOYEE, GRANTS, key="cancel", version="4"),
    )
    assert repeat.status_code == 200
    assert repeat.json()["version"] == "5"


def test_not_owner_and_revoked_authorization_are_rejected(
    opportunity_environment: OpportunityEnvironment,
) -> None:
    environment = opportunity_environment
    created = environment.client.post(
        "/api/v1/opportunities/requests",
        json=request_payload(intent="draft"),
        headers=environment.headers(EMPLOYEE, GRANTS, key="owned"),
    ).json()
    request_id = created["request_id"]

    other_read = environment.client.get(
        f"/api/v1/opportunities/requests/{request_id}",
        headers=environment.headers(OTHER, GRANTS),
    )
    assert other_read.status_code == 403
    assert other_read.json()["code"] == "SERVICE_REQUEST_OWNER_REQUIRED"

    revoked = environment.client.patch(
        f"/api/v1/opportunities/requests/{request_id}",
        json={
            "title": created["title"],
            "system": created["system"],
            "scope": created["scope"],
            "goal": created["goal"],
            "acceptance": created["acceptance"],
            "due_date": created["due_date"],
            "attachments": [],
            "intent": "submit",
        },
        headers=environment.headers(EMPLOYEE, set(), key="revoked", version="1"),
    )
    assert revoked.status_code == 403

    missing = environment.client.get(
        f"/api/v1/opportunities/requests/{uuid4()}",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert missing.status_code == 404

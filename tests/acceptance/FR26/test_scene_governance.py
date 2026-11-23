from typing import Any
from uuid import uuid4

from tests.acceptance.FR26.support import (
    EMPLOYEE,
    MANAGER,
    OTHER,
    OpportunityEnvironment,
    request_payload,
    scene_payload,
)

READ = {"opportunity.read"}
MANAGE = {"opportunity.manage"}
REQUEST_READ = {"service_request.read"}
REQUEST_WRITE = {"service_request.write"}
REQUEST_MANAGE = {"service_request.manage"}


def create_scene(
    environment: OpportunityEnvironment,
    *,
    readiness: bool = True,
    key: str = "scene",
) -> dict[str, Any]:
    readiness_ref = uuid4()
    if readiness:
        environment.readiness.approve(readiness_ref)
    payload = scene_payload(readiness_ref if readiness else None, uuid4())
    payload["title"] = f"门店经营日报-{key}"
    response = environment.client.post(
        "/api/v1/opportunities/scenes",
        json=payload,
        headers=environment.headers(MANAGER, MANAGE, key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_scene_readiness_comes_from_current_authority(
    opportunity_environment: OpportunityEnvironment,
) -> None:
    environment = opportunity_environment
    approved = create_scene(environment)
    assert approved["owner_name"] == "SIMULATED管理"
    assert approved["readiness_state"] == "APPROVED"
    assert approved["readiness_label"] == "已准入"
    assert approved["readiness_missing"] == []
    assert approved["status"] == "Operating"

    pending = create_scene(environment, readiness=False, key="scene-pending")
    assert pending["readiness_state"] == "PENDING_EVIDENCE"
    assert pending["readiness_label"] == "未准入"
    assert pending["readiness_missing"] == ["尚未引用 FR27 当前准入记录"]
    assert pending["status"] == "Preparing"

    listed = environment.client.get(
        "/api/v1/opportunities/scenes",
        headers=environment.headers(EMPLOYEE, READ),
    )
    assert listed.status_code == 200, listed.text
    page = listed.json()
    assert page["total"] == 2
    assert len(page["items"]) == 2

    denied = environment.client.post(
        "/api/v1/opportunities/scenes",
        json=scene_payload(None, None),
        headers=environment.headers(EMPLOYEE, READ, key="employee-scene"),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "OPPORTUNITY_SCOPE_DENIED"


def test_evidence_score_and_history_are_persisted(
    opportunity_environment: OpportunityEnvironment,
) -> None:
    environment = opportunity_environment
    scene = create_scene(environment)
    scene_id = scene["scene_id"]

    evidence = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/evidence",
        json={
            "scene_id": scene_id,
            "title": "门店操作访谈",
            "source": "佛山 · 门店操作访谈",
            "published_on": "2026-11-01",
            "checked_on": "2026-11-05",
            "version_label": "v1.2",
            "industry_fact": "人工汇总重复，数据时点难以统一。",
            "limits": "仅覆盖 12 家门店。",
            "business_step": "经营日报汇总",
            "locator": "访谈记录第 3 页",
            "state": "Verified",
            "note": "访谈对象为运营主管。",
        },
        headers=environment.headers(MANAGER, MANAGE, key="evidence"),
    )
    assert evidence.status_code == 201, evidence.text
    assert evidence.json()["state_label"] == "已核查"

    missing_check = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/evidence",
        json={
            "title": "未核查记录",
            "source": "SIMULATED",
            "published_on": "2026-11-01",
            "version_label": "v1",
            "industry_fact": "事实",
            "limits": "局限",
            "business_step": "步骤",
            "locator": "位置",
            "state": "Verified",
            "note": "依据",
        },
        headers=environment.headers(MANAGER, MANAGE, key="evidence-missing"),
    )
    assert missing_check.status_code == 422
    assert missing_check.json()["code"] == "EVIDENCE_CHECK_DATE_REQUIRED"

    listed = environment.client.get(
        f"/api/v1/opportunities/evidence?scene_id={scene_id}",
        headers=environment.headers(EMPLOYEE, READ),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1

    score = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/scores",
        json={
            "value_points": 28,
            "data_points": 24,
            "frequency_points": 20,
            "delivery_points": 20,
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "业务任务与资料完整。",
            "verified": True,
        },
        headers=environment.headers(
            MANAGER, MANAGE, key="score", version=scene["version"]
        ),
    )
    assert score.status_code == 201, score.text
    assert score.json()["weighted_score"] == "92.00"
    assert score.json()["score_state"] == "Known"

    incomplete = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/scores",
        json={
            "value_points": 28,
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "部分未知",
            "verified": True,
        },
        headers=environment.headers(MANAGER, MANAGE, key="score-incomplete"),
    )
    assert incomplete.status_code == 422
    assert incomplete.json()["code"] == "SCORE_UNKNOWN_INCOMPLETE"

    unknown = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/scores",
        json={
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "缺少真实评分。",
            "verified": True,
        },
        headers=environment.headers(MANAGER, MANAGE, key="score-unknown"),
    )
    assert unknown.status_code == 201, unknown.text
    assert unknown.json()["weighted_score"] is None
    assert unknown.json()["score_state"] == "Unknown"

    replay = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/scores",
        json={
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "缺少真实评分。",
            "verified": True,
        },
        headers=environment.headers(MANAGER, MANAGE, key="score-unknown"),
    )
    assert replay.status_code == 201
    assert replay.json()["score_id"] == unknown.json()["score_id"]

    stale = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/scores",
        json={
            "value_points": 1,
            "data_points": 1,
            "frequency_points": 1,
            "delivery_points": 1,
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "旧版本。",
            "verified": True,
        },
        headers=environment.headers(
            MANAGER, MANAGE, key="score-stale", version=scene["version"]
        ),
    )
    assert stale.status_code == 412
    assert stale.json()["code"] == "SCENE_VERSION_CONFLICT"

    scores = environment.client.get(
        f"/api/v1/opportunities/scenes/{scene_id}/scores",
        headers=environment.headers(EMPLOYEE, READ),
    )
    assert scores.status_code == 200
    assert scores.json()["total"] == 2

    history = environment.client.get(
        f"/api/v1/opportunities/scenes/{scene_id}/history",
        headers=environment.headers(EMPLOYEE, READ),
    )
    assert history.status_code == 200, history.text
    kinds = {item["kind"] for item in history.json()["items"]}
    assert {"evidence", "score"} <= kinds


def test_roadmap_review_exit_receipt_and_recovery(
    opportunity_environment: OpportunityEnvironment,
) -> None:
    environment = opportunity_environment
    scene = create_scene(environment)
    scene_id = scene["scene_id"]

    roadmap = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/roadmap",
        json={
            "near_term_goal": "完成广东 128 家门店经营日报应用",
            "long_term_goal": "扩展至其他运营区域",
            "priority": "P0",
            "dependencies": ["销售指标 v1.6", "门店对象 v2.1"],
            "resources": ["运营 2 人", "开发 2 人"],
            "acceptance_conditions": "日报核对时间减少 30%。",
            "receiver_id": str(MANAGER),
            "decision_version": "ROADMAP-v1.3",
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "业务任务与资料完整。",
        },
        headers=environment.headers(
            MANAGER, MANAGE, key="roadmap", version=scene["version"]
        ),
    )
    assert roadmap.status_code == 201, roadmap.text
    assert roadmap.json()["receiver_name"] == "SIMULATED管理"

    review = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/reviews",
        json={
            "decision": "CONTINUE",
            "scope": "广东 128 家门店",
            "readiness_ref": scene["readiness_ref"],
            "readiness_revision": scene["readiness_revision"],
            "value_record_ref": scene["value_record_ref"],
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "当前准入有效。",
        },
        headers=environment.headers(MANAGER, MANAGE, key="review"),
    )
    assert review.status_code == 201, review.text
    assert review.json()["decision_label"] == "继续"

    no_readiness = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/reviews",
        json={
            "decision": "CONTINUE",
            "scope": "广东 128 家门店",
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "缺少准入引用。",
        },
        headers=environment.headers(MANAGER, MANAGE, key="review-missing"),
    )
    assert no_readiness.status_code == 422
    assert no_readiness.json()["code"] == "READINESS_REFERENCE_REQUIRED"

    no_handoff = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/exits",
        json={
            "scope": "广东 128 家门店",
            "open_items": "2 项异常处置待接收",
            "receiver_id": str(MANAGER),
            "effective_at": "2026-11-30T00:00:00Z",
            "readiness_ref": scene["readiness_ref"],
            "value_record_ref": scene["value_record_ref"],
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "业务流程调整。",
            "handoff_refs": [],
        },
        headers=environment.headers(MANAGER, MANAGE, key="exit-no-handoff"),
    )
    assert no_handoff.status_code == 422
    assert no_handoff.json()["code"] == "EXIT_HANDOFF_REQUIRED"

    created = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/exits",
        json={
            "scope": "广东 128 家门店",
            "open_items": "2 项异常处置待接收",
            "receiver_id": str(MANAGER),
            "effective_at": "2026-11-30T00:00:00Z",
            "readiness_ref": scene["readiness_ref"],
            "value_record_ref": scene["value_record_ref"],
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "业务流程调整。",
            "handoff_refs": ["HANDOFF-FR30-001"],
        },
        headers=environment.headers(MANAGER, MANAGE, key="exit"),
    )
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "PendingHandoff"
    exit_id = created.json()["exit_id"]

    stop_result_ref = str(uuid4())
    open_items_receipt_ref = str(uuid4())
    receipt = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/exits/{exit_id}/receipts",
        json={
            "stop_result_ref": stop_result_ref,
            "open_items_receipt_ref": open_items_receipt_ref,
        },
        headers=environment.headers(MANAGER, MANAGE, key="receipt"),
    )
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()["status"] == "Completed"
    assert receipt.json()["status_label"] == "退出完成"

    repeated = environment.client.post(
        f"/api/v1/opportunities/scenes/{scene_id}/exits/{exit_id}/receipts",
        json={
            "stop_result_ref": stop_result_ref,
            "open_items_receipt_ref": open_items_receipt_ref,
        },
        headers=environment.headers(MANAGER, MANAGE, key="receipt"),
    )
    assert repeated.status_code == 200
    assert repeated.json()["version"] == receipt.json()["version"]

    refreshed = environment.client.get(
        f"/api/v1/opportunities/scenes/{scene_id}",
        headers=environment.headers(EMPLOYEE, READ),
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["status"] == "Exited"

    blocked_scene = create_scene(environment, key="scene-blocked")
    blocked = environment.client.post(
        f"/api/v1/opportunities/scenes/{blocked_scene['scene_id']}/exits",
        json={
            "scope": "广东 128 家门店",
            "open_items": "待接收事项",
            "receiver_id": str(MANAGER),
            "effective_at": "2026-12-01T00:00:00Z",
            "readiness_ref": blocked_scene["readiness_ref"],
            "value_record_ref": blocked_scene["value_record_ref"],
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "reason": "范围调整。",
            "handoff_refs": ["HANDOFF-FR30-002"],
        },
        headers=environment.headers(MANAGER, MANAGE, key="exit-blocked"),
    )
    assert blocked.status_code == 201, blocked.text
    environment.exit_authority.stop_completed = False
    rejected = environment.client.post(
        f"/api/v1/opportunities/scenes/{blocked_scene['scene_id']}"
        f"/exits/{blocked.json()['exit_id']}/receipts",
        json={
            "stop_result_ref": str(uuid4()),
            "open_items_receipt_ref": str(uuid4()),
        },
        headers=environment.headers(MANAGER, MANAGE, key="receipt-blocked"),
    )
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "EXIT_RECEIPT_NOT_CONFIRMED"


def test_request_summary_scope_and_management_list(
    opportunity_environment: OpportunityEnvironment,
) -> None:
    environment = opportunity_environment
    for index, actor in enumerate((EMPLOYEE, EMPLOYEE, OTHER)):
        created = environment.client.post(
            "/api/v1/opportunities/requests",
            json=request_payload(title=f"SIMULATED需求{index}"),
            headers=environment.headers(actor, REQUEST_WRITE, key=f"create-{index}"),
        )
        assert created.status_code == 201, created.text

    mine = environment.client.get(
        "/api/v1/opportunities/requests/summary?scope=mine",
        headers=environment.headers(EMPLOYEE, REQUEST_READ),
    )
    assert mine.status_code == 200, mine.text
    assert mine.json()["total"] == 2
    assert mine.json()["counts"]["Evaluating"] == 2

    organization = environment.client.get(
        "/api/v1/opportunities/requests/summary?scope=organization",
        headers=environment.headers(MANAGER, REQUEST_MANAGE),
    )
    assert organization.status_code == 200, organization.text
    assert organization.json()["total"] == 3

    denied = environment.client.get(
        "/api/v1/opportunities/requests/summary?scope=organization",
        headers=environment.headers(EMPLOYEE, REQUEST_READ),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "OPPORTUNITY_SCOPE_DENIED"

    listed = environment.client.get(
        "/api/v1/opportunities/requests?scope=organization",
        headers=environment.headers(MANAGER, REQUEST_MANAGE),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 3
    assert len(listed.json()["items"]) == 3

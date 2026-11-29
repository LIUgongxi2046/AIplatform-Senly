from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from senly.readiness.models import ReadinessCheckKind
from senly.readiness.service import seed_reference_data
from sqlalchemy import text

if TYPE_CHECKING:
    from .conftest import ReadinessEnvironment

OWNER = UUID("11111111-1111-4111-8111-111111111111")
RECEIVER = UUID("22222222-2222-4222-8222-222222222222")

ALL_GRANTS = {
    "use_case.read",
    "use_case.create",
    "use_case.update",
    "use_case.review",
    "use_case.approve",
    "use_case.exit",
    "readiness.read",
    "readiness.create",
    "readiness.update",
    "readiness.review",
    "readiness.approve",
    "readiness.exit",
    "opportunity.read",
    "opportunity.manage",
}


def full_use_case_payload(
    *,
    title: str = "门店经营日报用例",
    scene_code: str = "SCENE-REPORT",
    action: str | None = "生成异常核对单据并指派责任门店",
    final_receiver_id: str | None = str(RECEIVER),
) -> dict[str, Any]:
    return {
        "opportunity_id": str(uuid4()),
        "scene_code": scene_code,
        "title": title,
        "owner_id": str(OWNER),
        "scope_ref": str(uuid4()),
        "definition": {
            "five_elements": {
                "user_type": "区域运营主管",
                "interface": "B03 场景工作台",
                "decision": "判断昨日门店销售或毛利异常",
                "decision_inputs": ["ERP 日结报表 v1.6", "门店退款完成明细"],
                "action": action,
            },
            "trigger": "每日 08:30 ERP 日结汇总核验完成后触发",
            "process_ref": str(uuid4()),
            "exception_rules_ref": str(uuid4()),
            "final_receiver_id": final_receiver_id,
            "business_completion_ref": str(uuid4()),
            "diagnosis": {
                "personnel": {
                    "state": "Known",
                    "finding": "运营负责人及门店店长均具备独立查看能力",
                    "evidence_refs": ["EVI-DIAG-PERSONNEL-01"],
                },
                "collaboration": {
                    "state": "Known",
                    "finding": "FR30 交接单据流程已完成确认",
                    "evidence_refs": ["EVI-DIAG-COLLAB-01"],
                },
                "technology": {
                    "state": "Known",
                    "finding": "SIMULATED ERP 汇总接口和语义指标已接入",
                    "evidence_refs": ["EVI-DIAG-TECH-01"],
                },
            },
            "baseline_ref": str(uuid4()),
            "sample_dataset_ref": str(uuid4()),
            "acceptance_scope_ref": str(uuid4()),
            "responsibility_ref": str(uuid4()),
            "resource_plan_ref": str(uuid4()),
            "dev_maintainer": "平台工程组",
            "receiver_scope": "广东 128 家门店",
            "monthly_budget_yuan": "4000",
            "budget_basis": "平台月度运营预算",
            "evidence_ref": "EVI-UC-01",
            "notes": "五项要素与三维诊断初始登记",
        },
    }


def all_satisfied_checks() -> list[dict[str, Any]]:
    expires = (datetime.now(UTC) + timedelta(days=90)).isoformat()
    return [
        {
            "kind": kind.value,
            "evidence_refs": [f"EVI-{kind.value}-01"],
            "owner_id": str(OWNER),
            "expires_at": expires,
            "reason": f"{kind.value} 已核验完成",
        }
        for kind in ReadinessCheckKind
    ]


def test_full_readiness_approval_and_reread_bdd_fr27_a(
    readiness_env: ReadinessEnvironment,
) -> None:
    payload = full_use_case_payload()
    created_uc = readiness_env.client.post(
        "/api/v1/use-cases",
        json=payload,
        headers=readiness_env.headers(ALL_GRANTS, key="uc-create-1"),
    )
    assert created_uc.status_code == 201, created_uc.text
    uc = created_uc.json()
    assert uc["status"] == "PendingDiagnosis"

    replay_uc = readiness_env.client.post(
        "/api/v1/use-cases",
        json=payload,
        headers=readiness_env.headers(ALL_GRANTS, key="uc-create-1"),
    )
    assert replay_uc.status_code == 201
    assert replay_uc.json()["use_case_id"] == uc["use_case_id"]

    mutated = full_use_case_payload(title="篡改幂等标题")
    conflict_uc = readiness_env.client.post(
        "/api/v1/use-cases",
        json=mutated,
        headers=readiness_env.headers(ALL_GRANTS, key="uc-create-1"),
    )
    assert conflict_uc.status_code == 409
    assert conflict_uc.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    created_rd = readiness_env.client.post(
        "/api/v1/readiness",
        json={
            "use_case_id": uc["use_case_id"],
            "revision": "1",
            "owner_id": str(OWNER),
            "scope_ref": uc["scope_ref"],
            "evidence_ref": str(uuid4()),
            "checks": all_satisfied_checks(),
            "scope_version_label": "广东 128 家门店 / v2.4.1",
            "valid_until": (datetime.now(UTC) + timedelta(days=90)).isoformat(),
        },
        headers=readiness_env.headers(ALL_GRANTS, key="rd-create-1"),
    )
    assert created_rd.status_code == 201, created_rd.text
    rd = created_rd.json()
    assert rd["decision"] == "PENDING_REVIEW"
    assert rd["effective"] is False
    assert rd["missing_conditions"] == []

    approved_rd = readiness_env.client.post(
        f"/api/v1/readiness/{rd['readiness_id']}/approve",
        json={
            "readiness_ref": rd["readiness_id"],
            "readiness_revision": "1",
            "evidence_refs": ["EVI-APPROVE-01"],
            "owner_id": str(OWNER),
            "scope_ref": uc["scope_ref"],
            "reason": "全部九项条件与五项要素已核验通过",
        },
        headers=readiness_env.headers(ALL_GRANTS, key="rd-approve-1", version=rd["version"]),
    )
    assert approved_rd.status_code == 200, approved_rd.text
    approved_rd_data = approved_rd.json()
    assert approved_rd_data["decision"] == "APPROVED"
    assert approved_rd_data["effective"] is True
    assert approved_rd_data["decision_ref"] is not None

    reread_uc = readiness_env.client.get(
        f"/api/v1/use-cases/{uc['use_case_id']}",
        headers=readiness_env.headers({"use_case.read"}),
    )
    assert reread_uc.status_code == 200
    assert reread_uc.json()["status"] == "Admitted"
    assert reread_uc.json()["readiness_ref"] == rd["readiness_id"]
    assert readiness_env.count_audit("readiness_reviewed") == 1
    assert readiness_env.count_audit("use_case_state_changed") == 1

    with readiness_env.engine.begin() as connection:
        connection.execute(text(
            "UPDATE readiness.readiness_record SET valid_until=:valid_until "
            "WHERE environment_id=:environment AND organization_id=:organization "
            "AND readiness_id=:readiness"
        ), {"valid_until": datetime.now(UTC) - timedelta(seconds=1),
            "environment": str(readiness_env.environment_id),
            "organization": str(readiness_env.organization_id),
            "readiness": rd["readiness_id"]})
    expired = readiness_env.client.get(
        f"/api/v1/readiness/{rd['readiness_id']}", headers=readiness_env.headers({"readiness.read"}),
    )
    assert expired.status_code == 200
    assert expired.json()["decision"] == "APPROVED"
    assert expired.json()["effective"] is False
    assert "当前准入结论已超过有效期" in expired.json()["missing_conditions"]


def test_missing_evidence_blocks_admission_without_affecting_independent_use_case_bdd_fr27_b(
    readiness_env: ReadinessEnvironment,
) -> None:
    independent_uc = readiness_env.client.post(
        "/api/v1/use-cases",
        json=full_use_case_payload(title="独立保留用例", scene_code="SCENE-KEEP"),
        headers=readiness_env.headers(ALL_GRANTS, key="uc-keep"),
    ).json()

    incomplete_uc = readiness_env.client.post(
        "/api/v1/use-cases",
        json=full_use_case_payload(
            title="缺失条件用例",
            scene_code="SCENE-GAP",
            action=None,
            final_receiver_id=None,
        ),
        headers=readiness_env.headers(ALL_GRANTS, key="uc-gap"),
    ).json()

    partial_checks = [
        item for item in all_satisfied_checks() if item["kind"] != "INTERFACE"
    ]
    rd_gap = readiness_env.client.post(
        "/api/v1/readiness",
        json={
            "use_case_id": incomplete_uc["use_case_id"],
            "revision": "1",
            "owner_id": str(OWNER),
            "scope_ref": incomplete_uc["scope_ref"],
            "evidence_ref": str(uuid4()),
            "checks": partial_checks,
        },
        headers=readiness_env.headers(ALL_GRANTS, key="rd-gap"),
    ).json()
    assert rd_gap["decision"] == "PENDING_EVIDENCE"
    assert len(rd_gap["missing_conditions"]) >= 3

    denied = readiness_env.client.post(
        f"/api/v1/readiness/{rd_gap['readiness_id']}/approve",
        json={
            "evidence_refs": ["EVI-TRY-OVERRIDE"],
            "owner_id": str(OWNER),
            "scope_ref": incomplete_uc["scope_ref"],
            "reason": "尝试在缺失接口与接收人时直接准入",
        },
        headers=readiness_env.headers(
            ALL_GRANTS, key="rd-gap-approve", version=rd_gap["version"]
        ),
    )
    assert denied.status_code == 409
    assert denied.json()["code"] == "READINESS_CHECKS_INCOMPLETE"

    keep_check = readiness_env.client.get(
        f"/api/v1/use-cases/{independent_uc['use_case_id']}",
        headers=readiness_env.headers({"use_case.read"}),
    )
    assert keep_check.status_code == 200
    assert keep_check.json()["status"] == "PendingDiagnosis"


def test_resource_conflict_decision_and_scope_invalidation_across_opportunities_bdd_fr27_c_d(
    readiness_env: ReadinessEnvironment,
) -> None:
    uc1 = readiness_env.client.post(
        "/api/v1/use-cases",
        json=full_use_case_payload(title="经营日报用例", scene_code="SCENE-A"),
        headers=readiness_env.headers(ALL_GRANTS, key="uc-a"),
    ).json()
    uc2 = readiness_env.client.post(
        "/api/v1/use-cases",
        json=full_use_case_payload(title="库存异常用例", scene_code="SCENE-B"),
        headers=readiness_env.headers(ALL_GRANTS, key="uc-b"),
    ).json()

    res_decision = readiness_env.client.post(
        f"/api/v1/use-cases/{uc1['use_case_id']}/resource-decisions",
        json={
            "affected_use_case_ids": [uc2["use_case_id"]],
            "decision_type": "EXPERT_PRIORITY_ALLOCATION",
            "allocation_summary": "第4周临床与运营专家工时优先保障 SCENE-A，SCENE-B 顺延一周",
            "reason": "两项用例竞争同一门店运营专家和ERP数据工程排期",
            "evidence_refs": ["EVI-RES-DECISION-01"],
        },
        headers=readiness_env.headers(ALL_GRANTS, key="res-dec-1"),
    )
    assert res_decision.status_code == 201, res_decision.text
    list_dec = readiness_env.client.get(
        f"/api/v1/use-cases/{uc1['use_case_id']}/resource-decisions",
        headers=readiness_env.headers({"use_case.read"}),
    )
    assert list_dec.status_code == 200
    assert list_dec.json()["total"] == 1
    assert uc2["use_case_id"] in list_dec.json()["items"][0]["affected_use_case_ids"]

    rd1 = readiness_env.client.post(
        "/api/v1/readiness",
        json={
            "use_case_id": uc1["use_case_id"],
            "revision": "1",
            "owner_id": str(OWNER),
            "scope_ref": uc1["scope_ref"],
            "evidence_ref": str(uuid4()),
            "checks": all_satisfied_checks(),
            "valid_until": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
        },
        headers=readiness_env.headers(ALL_GRANTS, key="rd-a-1"),
    ).json()
    rd1 = readiness_env.client.post(
        f"/api/v1/readiness/{rd1['readiness_id']}/approve",
        json={
            "evidence_refs": ["EVI-RD-A1"],
            "owner_id": str(OWNER),
            "scope_ref": uc1["scope_ref"],
            "reason": "首批 128 家门店准入",
        },
        headers=readiness_env.headers(ALL_GRANTS, key="rd-a-1-app", version=rd1["version"]),
    ).json()
    assert rd1["effective"] is True

    scene_resp = readiness_env.client.post(
        "/api/v1/opportunities/scenes",
        json={
            "title": "门店经营日报（联动验证）",
            "domain": "经营分析",
            "owner_id": str(OWNER),
            "system": "BI 经营看板",
            "scope": "广东 128 家门店",
            "objective": "日报数据与结算记录一致，异常项有责任人。",
            "readiness_ref": rd1["readiness_id"],
            "readiness_revision": "1",
            "value_record_ref": str(uuid4()),
            "evidence_refs": ["EVI-REPORT-v1.2"],
            "dependencies": ["销售指标 v1.6", "门店对象 v2.1"],
            "criteria": [
                {
                    "condition": "日报数据与结算一致",
                    "registered": "118 / 120 通过",
                    "pending": "2 项跨日退款待复核",
                }
            ],
            "budget": "4000.00",
            "published_version": "v2.4.1",
        },
        headers=readiness_env.headers(ALL_GRANTS, key="opp-scene-1"),
    )
    assert scene_resp.status_code == 201, scene_resp.text
    scene = scene_resp.json()
    assert scene["readiness_state"] == "APPROVED"

    uc_latest = readiness_env.client.get(
        f"/api/v1/use-cases/{uc1['use_case_id']}",
        headers=readiness_env.headers({"use_case.read"}),
    ).json()
    patched_uc = readiness_env.client.patch(
        f"/api/v1/use-cases/{uc1['use_case_id']}",
        json={"scope_ref": str(uuid4())},
        headers=readiness_env.headers(
            ALL_GRANTS, key="uc-a-scope-change", version=uc_latest["version"]
        ),
    )
    assert patched_uc.status_code == 200, patched_uc.text
    assert patched_uc.json()["status"] == "PendingVerification"

    rd1_after = readiness_env.client.get(
        f"/api/v1/readiness/{rd1['readiness_id']}",
        headers=readiness_env.headers({"readiness.read"}),
    ).json()
    assert rd1_after["effective"] is False
    assert rd1_after["decision"] == "PENDING_REVIEW"
    assert any(item["status"] == "STALE" for item in rd1_after["checks"])

    scene_after = readiness_env.client.get(
        f"/api/v1/opportunities/scenes/{scene['scene_id']}",
        headers=readiness_env.headers({"opportunity.read"}),
    ).json()
    assert scene_after["readiness_state"] == "PENDING_REVIEW"


def test_cross_organization_rls_and_missing_grant_and_seed(
    readiness_env: ReadinessEnvironment,
) -> None:
    created = readiness_env.client.post(
        "/api/v1/use-cases",
        json=full_use_case_payload(title="组织A专属用例"),
        headers=readiness_env.headers(ALL_GRANTS, key="uc-org-a"),
    )
    assert created.status_code == 201
    uc_id = created.json()["use_case_id"]

    cross_org_get = readiness_env.client.get(
        f"/api/v1/use-cases/{uc_id}",
        headers=readiness_env.headers(
            {"use_case.read"}, org_id=readiness_env.other_organization_id
        ),
    )
    assert cross_org_get.status_code == 404

    cross_org_list = readiness_env.client.get(
        "/api/v1/use-cases",
        headers=readiness_env.headers(
            {"use_case.read"}, org_id=readiness_env.other_organization_id
        ),
    )
    assert cross_org_list.status_code == 200
    assert cross_org_list.json()["total"] == 0

    no_grant = readiness_env.client.get(
        "/api/v1/use-cases",
        headers=readiness_env.headers(set()),
    )
    assert no_grant.status_code == 403

    seed_reference_data(
        readiness_env.engine,
        readiness_env.environment_id,
        readiness_env.other_organization_id,
        actor_id=OWNER,
    )
    seed_reference_data(
        readiness_env.engine,
        readiness_env.environment_id,
        readiness_env.other_organization_id,
        actor_id=OWNER,
    )
    seeded_ucs = readiness_env.client.get(
        "/api/v1/use-cases",
        headers=readiness_env.headers(
            {"use_case.read"}, org_id=readiness_env.other_organization_id
        ),
    )
    assert seeded_ucs.status_code == 200
    assert seeded_ucs.json()["total"] == 2

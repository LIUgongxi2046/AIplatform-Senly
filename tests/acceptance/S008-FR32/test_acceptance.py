from uuid import uuid4

from tests.acceptance.group9_support import AcceptanceEnvironment

GRANTS = {
    "acceptance.read",
    "acceptance.create",
    "acceptance.review",
    "acceptance.record",
    "acceptance.handover",
}


def acceptance_body(name: str = "门店经营日报验收") -> dict[str, object]:
    return {
        "scene_id": "SCENE-REPORT",
        "scene_title": "门店经营日报",
        "name": name,
        "approved_scope": "广东 128 家门店",
        "config_version": "v2.4.1",
        "fixed_count": 120,
        "target_environment": "验收环境",
        "task_set_source": "原样本集位置与用途授权",
        "expected_conditions": "日报数据与结算记录一致",
    }


def test_acceptance_lifecycle(acceptance: AcceptanceEnvironment) -> None:
    created = acceptance.client.post(
        "/api/v1/acceptances",
        json=acceptance_body(),
        headers=acceptance.headers(GRANTS, key="acc-create-1"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["state"] == "Draft"
    acceptance_id = view["acceptance_id"]

    fetched = acceptance.client.get(
        f"/api/v1/acceptances/{acceptance_id}",
        headers=acceptance.headers(GRANTS),
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["name"] == "门店经营日报验收"

    listed = acceptance.client.get(
        "/api/v1/acceptances",
        headers=acceptance.headers(GRANTS),
    )
    assert listed.status_code == 200, listed.text
    assert any(item["acceptance_id"] == acceptance_id for item in listed.json()["items"])


def test_record_items_keeps_denominator(acceptance: AcceptanceEnvironment) -> None:
    create_headers = acceptance.headers(GRANTS, key="acc-create-2")
    create_headers["X-Test-Actor"] = str(uuid4())
    created = acceptance.client.post(
        "/api/v1/acceptances",
        json={**acceptance_body("库存建议验收"), "fixed_count": 2},
        headers=create_headers,
    )
    assert created.status_code == 201, created.text
    acceptance_id = created.json()["acceptance_id"]

    recorded = acceptance.client.post(
        f"/api/v1/acceptances/{acceptance_id}/items",
        json={
            "items": [
                {
                    "assertion": "正常样例符合业务口径",
                    "requested_result": "Passed",
                    "actual_result_ref": "EVI-1",
                    "evidence_refs": ["EVI-1"],
                    "notes": "已核对",
                    "independence": "Independent",
                },
                {
                    "assertion": "异常样例符合业务口径",
                    "requested_result": "NOT_RUN",
                    "evidence_refs": [],
                    "independence": "NOT_RUN",
                },
            ]
        },
        headers=acceptance.headers(GRANTS, key="acc-items-2"),
    )
    assert recorded.status_code == 200, recorded.text
    assert recorded.json()["original_denominator"] == 2

    listed = acceptance.client.get(
        f"/api/v1/acceptances/{acceptance_id}/items",
        headers=acceptance.headers(GRANTS),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["original_denominator"] == 2
    additional = acceptance.client.post(
        f"/api/v1/acceptances/{acceptance_id}/items",
        json={"items": [{"assertion": "增加未批准的核查项", "requested_result": "NOT_RUN"}]},
        headers=acceptance.headers(GRANTS, key="acc-items-extra"),
    )
    assert additional.status_code == 409, additional.text


def test_review_requires_all_passed(acceptance: AcceptanceEnvironment) -> None:
    created = acceptance.client.post(
        "/api/v1/acceptances",
        json=acceptance_body("资料核查验收"),
        headers=acceptance.headers(GRANTS, key="acc-create-3"),
    )
    assert created.status_code == 201, created.text
    acceptance_id = created.json()["acceptance_id"]

    recorded = acceptance.client.post(
        f"/api/v1/acceptances/{acceptance_id}/items",
        json={
            "items": [
                {
                    "assertion": "已核对项",
                    "requested_result": "NOT_RUN",
                    "evidence_refs": [],
                    "independence": "NOT_RUN",
                }
            ]
        },
        headers=acceptance.headers(GRANTS, key="acc-items-3"),
    )
    assert recorded.status_code == 200, recorded.text

    reviewed = acceptance.client.post(
        f"/api/v1/acceptances/{acceptance_id}/review",
        json={
            "review_decision": "通过复核",
            "result_diff": "未执行项保留",
            "evidence_ref": "EVI-REPORT-v1.2",
            "handling_basis": "待补充执行证据",
        },
        headers=acceptance.headers(GRANTS, key="acc-review-3"),
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["state"] == "ReviewPending"
    assert reviewed.json()["full_scope_received"] is False


def test_handover_creation(acceptance: AcceptanceEnvironment) -> None:
    create_headers = acceptance.headers(GRANTS, key="acc-create-4")
    create_headers["X-Test-Actor"] = str(uuid4())
    created = acceptance.client.post(
        "/api/v1/acceptances",
        json={**acceptance_body("任务恢复验收"), "fixed_count": 1},
        headers=create_headers,
    )
    assert created.status_code == 201, created.text
    acceptance_id = created.json()["acceptance_id"]

    repeated = acceptance.client.post(
        "/api/v1/acceptances",
        json={**acceptance_body("任务恢复验收"), "fixed_count": 1},
        headers=create_headers,
    )
    assert repeated.status_code == 201
    assert repeated.json()["acceptance_id"] == acceptance_id

    handover_body = {
        "receiver_team": "运营管理组",
        "asset_package": "经营日报 v2.4 资料包",
        "independent_operations": "独立完成日报核对与维护",
        "support_term": "ONGOING",
        "support_ends_at": None,
        "evidence_ref": "EVI-REPORT-v1.2",
        "handling_basis": "接收团队与支持条件已确认",
    }
    premature = acceptance.client.post(
        f"/api/v1/acceptances/{acceptance_id}/handover", json=handover_body,
        headers=acceptance.headers(GRANTS, key="acc-handover-premature"),
    )
    assert premature.status_code == 409, premature.text

    items = {"items": [{"assertion": "原任务可独立恢复", "requested_result": "Passed",
                         "actual_result_ref": "EVI-RECOVERY", "evidence_refs": ["EVI-RECOVERY"],
                         "independence": "Independent"}]}
    own_headers = {**create_headers, "Idempotency-Key": "acc-self-verification"}
    own_result = acceptance.client.post(
        f"/api/v1/acceptances/{acceptance_id}/items", json=items, headers=own_headers,
    )
    assert own_result.status_code == 409, own_result.text
    recorded = acceptance.client.post(
        f"/api/v1/acceptances/{acceptance_id}/items", json=items,
        headers=acceptance.headers(GRANTS, key="acc-record-independent"),
    )
    assert recorded.status_code == 200, recorded.text
    reviewed = acceptance.client.post(
        f"/api/v1/acceptances/{acceptance_id}/review",
        json={"review_decision": "通过复核", "result_diff": "全部核验",
              "evidence_ref": "EVI-RECOVERY", "handling_basis": "使用独立账号操作"},
        headers=acceptance.headers(GRANTS, key="acc-review-independent"),
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["full_scope_received"] is True

    handover = acceptance.client.post(
        f"/api/v1/acceptances/{acceptance_id}/handover",
        json=handover_body,
        headers=acceptance.headers(GRANTS, key="acc-handover-4"),
    )
    assert handover.status_code == 201, handover.text
    assert handover.json()["state"] == "Received"

    fetched = acceptance.client.get(
        f"/api/v1/acceptances/{acceptance_id}/handover",
        headers=acceptance.headers(GRANTS),
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["receiver_team"] == "运营管理组"

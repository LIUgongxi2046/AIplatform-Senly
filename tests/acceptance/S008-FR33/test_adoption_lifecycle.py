from typing import Any
from uuid import uuid4

from tests.acceptance.adoption_support import (
    EMPLOYEE,
    MANAGER,
    AdoptionEnvironment,
    check_payload,
    cohort_payload,
    expansion_payload,
    support_definition_payload,
    support_record_payload,
    support_verify_payload,
    task_payload,
    value_record_payload,
)

READ = {"adoption.read"}
MANAGE = {"adoption.manage"}
RECORD = {"adoption.record"}
VERIFY = {"adoption.verify"}
CONFIRM = {"adoption.confirm"}
TASKS = {"adoption.read_tasks"}
VALUE_READ = {"value_record.read"}
VALUE_RECORD = {"value_record.record"}
VALUE_VERIFY = {"value_record.verify"}
VALUE_CONFIRM = {"value_record.finance_confirm"}
SUPPORT_READ = {"support_item.read"}
SUPPORT_RECORD = {"support_item.record"}
SUPPORT_VERIFY = {"support_item.verify"}
SUPPORT_CONFIRM = {"support_item.confirm"}
EXPANSION_READ = {"expansion_review.read"}
EXPANSION_MANAGE = {"expansion_review.manage"}


def create_cohort(
    environment: AdoptionEnvironment,
    *,
    key: str = "cohort",
) -> dict[str, Any]:
    response = environment.client.post(
        "/api/v1/adoption",
        json=cohort_payload(),
        headers=environment.headers(MANAGER, MANAGE, key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()


def record_task(
    environment: AdoptionEnvironment,
    cohort_id: str,
    payload: dict[str, Any],
    *,
    key: str,
) -> dict[str, Any]:
    response = environment.client.post(
        f"/api/v1/adoption/{cohort_id}/record",
        json=payload,
        headers=environment.headers(MANAGER, RECORD, key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_cohort_create_and_summary_are_zero(
    adoption_environment: AdoptionEnvironment,
) -> None:
    environment = adoption_environment
    created = create_cohort(environment)
    assert created["version"] == "1"
    summary = created["summary"]
    assert summary["all_tasks"] == "0"
    assert summary["eligible"] == "0"
    assert summary["entered_ai"] == "0"
    assert created["verification_ref"] is None
    assert created["business_confirmation_ref"] is None
    assert environment.count_audit("adoption.cohort_created") == 1

    fetched = environment.client.get(
        f"/api/v1/adoption/{created['resource_id']}",
        headers=environment.headers(EMPLOYEE, READ),
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["resource_id"] == created["resource_id"]


def test_task_records_update_summary(adoption_environment: AdoptionEnvironment) -> None:
    environment = adoption_environment
    cohort = create_cohort(environment)
    cohort_id = cohort["resource_id"]

    record_task(
        environment,
        cohort_id,
        task_payload(
            business_key="BIZ-202611-0001",
            source_task_ref="RUN-1107-0842",
            adoption="ORIGINAL",
            business_complete=True,
            quality_accepted=True,
        ),
        key="t1",
    )
    record_task(
        environment,
        cohort_id,
        task_payload(
            expected_version="2",
            business_key="BIZ-202611-0002",
            source_task_ref="RUN-1107-0841",
            run_id=str(uuid4()),
            adoption="MODIFIED",
            business_complete=False,
            quality_accepted=False,
        ),
        key="t2",
    )
    third = record_task(
        environment,
        cohort_id,
        task_payload(
            expected_version="3",
            business_key="BIZ-202611-0003",
            source_task_ref="RUN-1107-0840",
            run_id=None,
            entered_ai=False,
            adoption="UNUSED",
            business_complete=False,
            quality_accepted=False,
        ),
        key="t3",
    )

    summary = third["summary"]
    assert summary["all_tasks"] == "3"
    assert summary["eligible"] == "3"
    assert summary["entered_ai"] == "2"
    assert summary["adopted_original"] == "1"
    assert summary["adopted_modified"] == "1"
    assert summary["adopted_completed"] == "1"
    assert summary["completed"] == "1"
    assert summary["quality_accepted"] == "1"
    assert summary["unused"] == "1"

    listed = environment.client.get(
        f"/api/v1/adoption/{cohort_id}/tasks?entered_ai=true",
        headers=environment.headers(EMPLOYEE, TASKS),
    )
    assert listed.status_code == 200, listed.text
    assert len(listed.json()["items"]) == 2


def test_task_observations_respect_cohort_window(adoption_environment: AdoptionEnvironment) -> None:
    environment = adoption_environment
    cohort = create_cohort(environment)
    cohort_id = cohort["resource_id"]
    start = cohort["definition"]["start_at"]
    end = cohort["definition"]["end_at"]
    record_task(environment, cohort_id, task_payload(occurred_at=start), key="start")

    for key, outside in (
        ("early", "2026-10-31T23:59:59Z"),
        ("late", "2026-11-08T00:00:00Z"),
    ):
        rejected = environment.client.post(
            f"/api/v1/adoption/{cohort_id}/record",
            json=task_payload(expected_version="2", occurred_at=outside),
            headers=environment.headers(MANAGER, RECORD, key=key),
        )
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["code"] == "TASK_OUTSIDE_OBSERVATION_WINDOW"

    record_task(
        environment,
        cohort_id,
        task_payload(expected_version="2", business_key="BIZ-WINDOW-END", occurred_at=end),
        key="end",
    )
    current = environment.client.get(
        f"/api/v1/adoption/{cohort_id}", headers=environment.headers(EMPLOYEE, READ)
    )
    assert current.status_code == 200, current.text
    assert current.json()["version"] == "3"
    assert current.json()["summary"]["all_tasks"] == "2"
    listing = environment.client.get(
        f"/api/v1/adoption/{cohort_id}/tasks", headers=environment.headers(EMPLOYEE, TASKS)
    )
    assert listing.status_code == 200, listing.text
    assert [item["observation"]["occurred_at"] for item in listing.json()["items"]] == [end, start]


def test_task_validation_conflicts(adoption_environment: AdoptionEnvironment) -> None:
    environment = adoption_environment
    cohort = create_cohort(environment)
    cohort_id = cohort["resource_id"]

    response = environment.client.post(
        f"/api/v1/adoption/{cohort_id}/record",
        json=task_payload(entered_ai=True, eligible=False),
        headers=environment.headers(MANAGER, RECORD, key="bad"),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "TASK_ELIGIBILITY_CONFLICT"


def test_cohort_verify_and_confirm(adoption_environment: AdoptionEnvironment) -> None:
    environment = adoption_environment
    cohort = create_cohort(environment)
    cohort_id = cohort["resource_id"]

    verified = environment.client.post(
        f"/api/v1/adoption/{cohort_id}/verify",
        json=check_payload(expected_version="1"),
        headers=environment.headers(MANAGER, VERIFY, key="verify"),
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["verification_ref"] is not None

    confirmed = environment.client.post(
        f"/api/v1/adoption/{cohort_id}/confirm",
        json=check_payload(expected_version="2"),
        headers=environment.headers(MANAGER, CONFIRM, key="confirm"),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["business_confirmation_ref"] is not None


def test_value_record_finance_confirmation(
    adoption_environment: AdoptionEnvironment,
) -> None:
    environment = adoption_environment
    cohort = create_cohort(environment)
    created = environment.client.post(
        "/api/v1/value-records",
        json=value_record_payload(
            task_cohort_id=cohort["resource_id"], scope_ref=cohort["definition"]["scope_ref"]
        ),
        headers=environment.headers(MANAGER, VALUE_RECORD, key="value"),
    )
    assert created.status_code == 201, created.text
    record_id = created.json()["resource_id"]
    assert created.json()["calculation_state"] == "INSUFFICIENT_EVIDENCE"

    verified = environment.client.post(
        f"/api/v1/value-records/{record_id}/verify",
        json=check_payload(expected_version="1"),
        headers=environment.headers(MANAGER, VALUE_VERIFY, key="v-verify"),
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["calculation_state"] == "OBSERVED"

    confirmed = environment.client.post(
        f"/api/v1/value-records/{record_id}/confirm",
        json=check_payload(expected_version="2"),
        headers=environment.headers(EMPLOYEE, VALUE_CONFIRM, key="v-confirm"),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["calculation_state"] == "CONFIRMED"
    assert confirmed.json()["confirmed_by"] == str(EMPLOYEE)


def test_value_record_confirm_requires_baseline(
    adoption_environment: AdoptionEnvironment,
) -> None:
    environment = adoption_environment
    cohort = create_cohort(environment)
    created = environment.client.post(
        "/api/v1/value-records",
        json=value_record_payload(
            task_cohort_id=cohort["resource_id"],
            scope_ref=cohort["definition"]["scope_ref"],
            baseline_ref=None,
            comparison_ref=None,
        ),
        headers=environment.headers(MANAGER, VALUE_RECORD, key="value-bare"),
    )
    assert created.status_code == 201, created.text
    record_id = created.json()["resource_id"]

    confirmed = environment.client.post(
        f"/api/v1/value-records/{record_id}/confirm",
        json=check_payload(expected_version="1"),
        headers=environment.headers(MANAGER, VALUE_CONFIRM, key="v-confirm-bare"),
    )
    assert confirmed.status_code == 422
    assert confirmed.json()["code"] == "VALUE_CONFIRM_INCOMPLETE"


def test_support_item_lifecycle(adoption_environment: AdoptionEnvironment) -> None:
    environment = adoption_environment
    created = environment.client.post(
        "/api/v1/support-items",
        json=support_definition_payload(),
        headers=environment.headers(MANAGER, SUPPORT_RECORD, key="support"),
    )
    assert created.status_code == 200, created.text
    item_id = created.json()["resource_id"]
    assert created.json()["state"] == "Open"

    resolved = environment.client.post(
        f"/api/v1/support-items/{item_id}/record",
        json=support_record_payload(expected_version="1"),
        headers=environment.headers(MANAGER, SUPPORT_RECORD, key="s-record"),
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["state"] == "Resolved"

    verified = environment.client.post(
        f"/api/v1/support-items/{item_id}/verify",
        json=support_verify_payload(expected_version="2"),
        headers=environment.headers(MANAGER, SUPPORT_VERIFY, key="s-verify"),
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["state"] == "Verified"

    confirmed = environment.client.post(
        f"/api/v1/support-items/{item_id}/confirm",
        json=check_payload(expected_version="3"),
        headers=environment.headers(MANAGER, SUPPORT_CONFIRM, key="s-confirm"),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["state"] == "Closed"


def test_expansion_review_requires_confirmation(
    adoption_environment: AdoptionEnvironment,
) -> None:
    environment = adoption_environment
    denied = environment.client.post(
        "/api/v1/expansion-reviews",
        json=expansion_payload(confirmed=False),
        headers=environment.headers(MANAGER, EXPANSION_MANAGE, key="expand-bad"),
    )
    assert denied.status_code == 422
    assert denied.json()["code"] == "EXPANSION_CHECK_REQUIRED"

    created = environment.client.post(
        "/api/v1/expansion-reviews",
        json=expansion_payload(),
        headers=environment.headers(MANAGER, EXPANSION_MANAGE, key="expand"),
    )
    assert created.status_code == 201, created.text
    assert created.json()["decision_label"] == "验证后批准"

    listed = environment.client.get(
        "/api/v1/expansion-reviews",
        headers=environment.headers(EMPLOYEE, EXPANSION_READ),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1


def test_permission_denied(adoption_environment: AdoptionEnvironment) -> None:
    environment = adoption_environment
    denied = environment.client.post(
        "/api/v1/adoption",
        json=cohort_payload(),
        headers=environment.headers(EMPLOYEE, READ, key="denied"),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "ADOPTION_SCOPE_DENIED"


def test_idempotency_and_version_conflict(
    adoption_environment: AdoptionEnvironment,
) -> None:
    environment = adoption_environment
    definition = cohort_payload()
    headers = environment.headers(MANAGER, MANAGE, key="cohort-idem")
    first = environment.client.post("/api/v1/adoption", json=definition, headers=headers)
    assert first.status_code == 201, first.text
    cohort_id = first.json()["resource_id"]

    replay = environment.client.post(
        "/api/v1/adoption",
        json=definition,
        headers=headers,
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["resource_id"] == cohort_id

    changed = environment.client.post(
        "/api/v1/adoption", json={**definition, "name": "另外一个采用队列"}, headers=headers
    )
    assert changed.status_code == 409, changed.text
    assert changed.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    stale = environment.client.post(
        f"/api/v1/adoption/{cohort_id}/record",
        json=task_payload(expected_version="99"),
        headers=environment.headers(MANAGER, RECORD, key="stale"),
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "VERSION_CONFLICT"

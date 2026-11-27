from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any
from uuid import UUID

from sqlalchemy import text

OTHER = UUID("33333333-3333-4333-8333-333333333333")
MANAGER = UUID("22222222-2222-4222-8222-222222222222")

READ_GRANTS = {"training.course.read"}
PROGRESS_GRANTS = {"training.course.read", "training.progress.write"}
EXAM_GRANTS = {"training.course.read", "training.attempt.submit", "training.attempt.read"}


def first_course_id(training: Any) -> str:
    listing = training.client.get(
        "/api/v1/training/courses",
        headers=training.headers(READ_GRANTS),
    )
    assert listing.status_code == 200, listing.text
    return listing.json()["items"][0]["course_id"]


def table_count(training: Any, name: str) -> int:
    with training.engine.connect() as connection:
        return int(
            connection.execute(
                text(
                    f"SELECT count(*) FROM training.{name} "
                    "WHERE environment_id=:environment AND organization_id=:organization"
                ),
                {
                    "environment": str(training.environment_id),
                    "organization": str(training.organization_id),
                },
            ).scalar_one()
        )


def correct_answers() -> dict[str, Any]:
    return {
        "question_bank_version": "v2.1",
        "answers": [
            {"question_index": 0, "answer": "营业数据核对"},
            {"question_index": 1, "answer": "门店负责人"},
        ],
    }


def test_list_courses_returns_published_course_directory(training: Any) -> None:
    response = training.client.get(
        "/api/v1/training/courses",
        headers=training.headers(READ_GRANTS),
    )
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["total"] == 3
    titles = {item["title"] for item in document["items"]}
    assert titles == {"门店开闭店操作", "商品陈列规范", "会员服务标准"}
    first = next(item for item in document["items"] if item["course_number"] == "TRN-OPS-001")
    assert first["position"] == "门店运营"
    assert first["chapter_count"] == 2
    assert first["syllabus_version"] == "v2.1"
    assert first["enrollment_state"] is None
    assert first["enrollment_label"] is None
    assert first["progress"] is None
    assert first["can_learn"] is True
    assert first["can_exam"] is True


def test_list_courses_filters_by_query(training: Any) -> None:
    filtered = training.client.get(
        "/api/v1/training/courses?query=陈列",
        headers=training.headers(READ_GRANTS),
    )
    assert filtered.status_code == 200, filtered.text
    document = filtered.json()
    assert document["total"] == 1
    assert document["items"][0]["title"] == "商品陈列规范"


def test_get_course_returns_chapters_and_enrollment(training: Any) -> None:
    identifier = first_course_id(training)
    response = training.client.get(
        f"/api/v1/training/courses/{identifier}",
        headers=training.headers(READ_GRANTS),
    )
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["course_number"] == "TRN-OPS-001"
    assert document["title"] == "门店开闭店操作"
    assert document["syllabus_version"] == "v2.1"
    assert [chapter["title"] for chapter in document["chapters"]] == [
        "开店与闭店操作",
        "营业数据核对",
    ]
    assert document["enrollment"] is None
    assert document["can_learn"] is True
    assert document["can_exam"] is True


def test_course_directory_and_detail_enforce_current_position(training: Any) -> None:
    course = first_course_id(training)
    path = "/api/v1/training/courses"
    headers = training.headers(READ_GRANTS, actor=OTHER)
    directory = training.client.get(path, headers=headers)
    assert directory.status_code == 200
    assert directory.json()["items"] == []
    assert directory.json()["total"] == 0
    detail = training.client.get(f"{path}/{course}", headers=headers)
    assert detail.status_code == 403
    assert detail.json()["code"] == "COURSE_POSITION_DENIED"


def test_save_progress_creates_enrollment_and_is_idempotent(training: Any) -> None:
    identifier = first_course_id(training)
    payload = {"completed_chapters": [0, 1], "intent": "complete"}
    created = training.client.post(
        f"/api/v1/training/courses/{identifier}/progress",
        json=payload,
        headers=training.headers(PROGRESS_GRANTS, key="progress-1"),
    )
    assert created.status_code == 200, created.text
    enrollment = created.json()
    assert enrollment["course_id"] == identifier
    assert enrollment["progress"] == 100
    assert enrollment["state"] == "PendingExam"
    assert enrollment["state_label"] == "待考核"
    assert enrollment["completed_chapters"] == [0, 1]
    assert table_count(training, "enrollment") == 1

    replay = training.client.post(
        f"/api/v1/training/courses/{identifier}/progress",
        json=payload,
        headers=training.headers(PROGRESS_GRANTS, key="progress-1"),
    )
    assert replay.status_code == 200
    assert replay.json()["enrollment_id"] == enrollment["enrollment_id"]
    assert table_count(training, "enrollment") == 1

    conflict = training.client.post(
        f"/api/v1/training/courses/{identifier}/progress",
        json={"completed_chapters": [0], "intent": "save"},
        headers=training.headers(PROGRESS_GRANTS, key="progress-1"),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_get_exam_returns_question_bank(training: Any) -> None:
    identifier = first_course_id(training)
    response = training.client.get(
        f"/api/v1/training/courses/{identifier}/exam",
        headers=training.headers(READ_GRANTS),
    )
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["question_bank_version"] == "v2.1"
    assert document["can_submit"] is True
    assert [question["question"] for question in document["questions"]] == [
        "闭店前必须完成的核对动作是",
        "营业数据核对的责任人是",
    ]
    assert document["questions"][0]["options"] == [
        "营业数据核对",
        "直接锁门",
        "无需核对",
        "仅关闭照明",
    ]


def test_submit_attempt_scores_and_records_unique_attempt(training: Any) -> None:
    identifier = first_course_id(training)
    submitted = training.client.post(
        f"/api/v1/training/courses/{identifier}/attempts",
        json=correct_answers(),
        headers=training.headers(EXAM_GRANTS, key="attempt-1"),
    )
    assert submitted.status_code == 201, submitted.text
    attempt = submitted.json()
    assert attempt["score"] == 100
    assert attempt["pass_score"] == 60
    assert attempt["passed"] is True
    assert attempt["state"] == "Scored"
    assert attempt["state_label"] == "已评分"
    assert attempt["retraining_requirement"] is None
    assert [item["correct"] for item in attempt["score_basis"]] == [True, True]
    assert table_count(training, "attempt") == 1

    replay = training.client.post(
        f"/api/v1/training/courses/{identifier}/attempts",
        json=correct_answers(),
        headers=training.headers(EXAM_GRANTS, key="attempt-1"),
    )
    assert replay.status_code == 201
    assert replay.json()["attempt_id"] == attempt["attempt_id"]
    assert table_count(training, "attempt") == 1

    read_back = training.client.get(
        f"/api/v1/training/attempts/{attempt['attempt_id']}",
        headers=training.headers({"training.attempt.read"}),
    )
    assert read_back.status_code == 200
    assert read_back.json()["attempt_number"] == attempt["attempt_number"]
    assert read_back.json()["passed"] is True


def test_organization_attempt_permission_only_reads_own_results(training: Any) -> None:
    identifier = first_course_id(training)
    submitted = training.client.post(
        f"/api/v1/training/courses/{identifier}/attempts",
        json=correct_answers(),
        headers=training.headers(EXAM_GRANTS, key="original-attempt"),
    )
    assert submitted.status_code == 201
    path = f"/api/v1/training/attempts/{submitted.json()['attempt_id']}"
    own = training.client.get(path, headers=training.headers({"training.attempt.read"}))
    assert own.status_code == 200
    restricted = training.client.get(
        path, headers=training.headers({"training.attempt.read"}, actor=MANAGER)
    )
    assert restricted.status_code == 404
    assert restricted.json()["code"] == "ATTEMPT_UNAVAILABLE"
    course_path = f"/api/v1/training/courses/{identifier}"
    for path in (course_path, f"{course_path}/exam"):
        manager_view = training.client.get(
            path, headers=training.headers(READ_GRANTS, actor=MANAGER)
        )
        assert manager_view.status_code == 200
        assert manager_view.json()["latest_attempt_id"] is None


def test_failed_attempt_marks_retraining(training: Any) -> None:
    identifier = first_course_id(training)
    payload = {
        "question_bank_version": "v2.1",
        "answers": [
            {"question_index": 0, "answer": "营业数据核对"},
            {"question_index": 1, "answer": "任意访客"},
        ],
    }
    course_url = f"/api/v1/training/courses/{identifier}"
    completed = {"completed_chapters": [0, 1], "intent": "complete"}
    progress = training.client.post(
        f"{course_url}/progress",
        json=completed,
        headers=training.headers(PROGRESS_GRANTS, key="learn-first"),
    )
    assert progress.json()["state"] == "PendingExam"
    submitted = training.client.post(
        f"/api/v1/training/courses/{identifier}/attempts",
        json=payload,
        headers=training.headers(EXAM_GRANTS, key="attempt-fail"),
    )
    assert submitted.status_code == 201, submitted.text
    attempt = submitted.json()
    assert attempt["score"] == 50
    assert attempt["passed"] is False
    assert attempt["state"] == "Retraining"
    assert attempt["state_label"] == "需复训"
    assert attempt["retraining_requirement"] == "成绩未达到通过线，需要重新学习课程后再次考核。"
    course = training.client.get(course_url, headers=training.headers(READ_GRANTS)).json()
    assert course["enrollment"]["state"] == "Retraining"
    assert course["latest_attempt_id"] == attempt["attempt_id"]
    restart = training.client.post(
        f"{course_url}/progress",
        json={"completed_chapters": [], "intent": "save"},
        headers=training.headers(PROGRESS_GRANTS, key="learn-restart"),
    )
    assert restart.json()["progress"] == 0
    assert restart.json()["state"] == "Learning"
    training.client.post(
        f"{course_url}/progress",
        json=completed,
        headers=training.headers(PROGRESS_GRANTS, key="learn-again"),
    ).raise_for_status()
    passed = training.client.post(
        f"{course_url}/attempts",
        json=correct_answers(),
        headers=training.headers(EXAM_GRANTS, key="attempt-pass"),
    ).json()
    course = training.client.get(course_url, headers=training.headers(READ_GRANTS)).json()
    assert course["enrollment"]["state"] == "Completed"
    assert course["latest_attempt_id"] == passed["attempt_id"]
    for headers, expected in (
        (training.headers(READ_GRANTS), 1),
        (training.headers(READ_GRANTS, actor=MANAGER), 0),
    ):
        filtered = training.client.get(
            "/api/v1/training/courses?status=Completed",
            headers=headers,
        )
        assert filtered.status_code == 200
        assert filtered.json()["total"] == expected
    original = training.client.get(
        f"/api/v1/training/attempts/{attempt['attempt_id']}",
        headers=training.headers({"training.attempt.read"}),
    ).json()
    assert original == attempt


def test_shared_request_key_cannot_read_another_employees_training_records(training: Any) -> None:
    course_path = f"/api/v1/training/courses/{first_course_id(training)}"
    for endpoint, grants, body, expected in (
        ("attempts", EXAM_GRANTS, correct_answers(), 201),
        ("progress", PROGRESS_GRANTS, {"completed_chapters": [0], "intent": "save"}, 200),
    ):
        path = f"{course_path}/{endpoint}"
        original = training.client.post(
            path, json=body, headers=training.headers(grants, key="same-training-request")
        )
        assert original.status_code == expected
        rejected = training.client.post(
            path,
            json=body,
            headers=training.headers(grants, actor=MANAGER, key="same-training-request"),
        )
        assert rejected.status_code == 409
        assert rejected.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert table_count(training, "attempt") == 1
    assert table_count(training, "enrollment") == 1


def test_concurrent_attempts_reuse_one_result_and_assign_distinct_numbers(training: Any) -> None:
    endpoint = f"/api/v1/training/courses/{first_course_id(training)}/attempts"
    keys = ("parallel-original", "parallel-original", "parallel-second", "parallel-third")
    start = Barrier(len(keys), timeout=15)

    def submit(key: str) -> Any:
        start.wait()
        return training.client.post(
            endpoint, json=correct_answers(), headers=training.headers(EXAM_GRANTS, key=key)
        )

    with ThreadPoolExecutor(max_workers=len(keys)) as pool:
        responses = list(pool.map(submit, keys))
    assert [response.status_code for response in responses] == [201] * len(keys)
    attempts = [response.json() for response in responses]
    assert attempts[0]["attempt_id"] == attempts[1]["attempt_id"]
    assert sorted({attempt["attempt_number"] for attempt in attempts}) == [
        "EXAM-00001", "EXAM-00002", "EXAM-00003"
    ]
    assert table_count(training, "attempt") == 3
    assert table_count(training, "enrollment") == 1


def test_stale_question_bank_version_is_rejected(training: Any) -> None:
    identifier = first_course_id(training)
    payload = correct_answers()
    payload["question_bank_version"] = "v1.0"
    submitted = training.client.post(
        f"/api/v1/training/courses/{identifier}/attempts",
        json=payload,
        headers=training.headers(EXAM_GRANTS, key="attempt-stale"),
    )
    assert submitted.status_code == 409
    assert submitted.json()["code"] == "QUESTION_BANK_VERSION_STALE"
    assert table_count(training, "attempt") == 0


def test_incomplete_or_invalid_attempt_never_creates_a_score(training: Any) -> None:
    identifier = first_course_id(training)
    endpoint = f"/api/v1/training/courses/{identifier}/attempts"
    complete = correct_answers()
    partial = {**complete, "answers": [{"question_index": 0, "answer": "营业数据核对"}]}
    invalid = {
        **complete,
        "answers": [
            {"question_index": 0, "answer": "题库未提供的选项"},
            {"question_index": 1, "answer": "门店负责人"},
        ],
    }
    for body, code in ((partial, "ATTEMPT_INCOMPLETE"), (invalid, "ANSWER_OPTION_INVALID")):
        result = training.client.post(
            endpoint, json=body, headers=training.headers(EXAM_GRANTS, key="attempt-complete")
        )
        assert result.status_code == 422, result.text
        assert result.json()["code"] == code
        assert table_count(training, "attempt") == 0
    submitted = training.client.post(
        endpoint, json=complete, headers=training.headers(EXAM_GRANTS, key="attempt-complete")
    )
    assert submitted.status_code == 201, submitted.text
    assert submitted.json()["score"] == 100
    assert table_count(training, "attempt") == 1


def test_unknown_question_index_is_rejected(training: Any) -> None:
    identifier = first_course_id(training)
    payload = {
        "question_bank_version": "v2.1",
        "answers": [{"question_index": 9, "answer": "营业数据核对"}],
    }
    submitted = training.client.post(
        f"/api/v1/training/courses/{identifier}/attempts",
        json=payload,
        headers=training.headers(EXAM_GRANTS, key="attempt-index"),
    )
    assert submitted.status_code == 422
    assert submitted.json()["code"] == "QUESTION_INDEX_INVALID"
    assert table_count(training, "attempt") == 0


def test_other_position_is_denied_from_exam(training: Any) -> None:
    identifier = first_course_id(training)
    denied = training.client.get(
        f"/api/v1/training/courses/{identifier}/exam",
        headers=training.headers(READ_GRANTS, actor=OTHER),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "COURSE_POSITION_DENIED"


def test_missing_grant_is_denied(training: Any) -> None:
    denied = training.client.get(
        "/api/v1/training/courses",
        headers=training.headers(set()),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "TRAINING_SCOPE_DENIED"


def test_list_attempts_supports_refresh_reread(training: Any) -> None:
    identifier = first_course_id(training)
    submitted = training.client.post(
        f"/api/v1/training/courses/{identifier}/attempts",
        json=correct_answers(),
        headers=training.headers(EXAM_GRANTS, key="attempt-list-1"),
    )
    assert submitted.status_code == 201, submitted.text
    listed = training.client.get(
        f"/api/v1/training/courses/{identifier}/attempts",
        headers=training.headers({"training.attempt.read"}),
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 1
    assert body["items"][0]["attempt_id"] == submitted.json()["attempt_id"]
    assert body["items"][0]["passed"] is True

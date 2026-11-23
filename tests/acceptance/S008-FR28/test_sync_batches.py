from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

from sqlalchemy import text

READ = {"data_sync.read"}
WRITE = {"data_sync.read", "data_sync.write"}


def test_batch_listing_filter_and_detail(data: Any) -> None:
    listing = data.client.get(
        "/api/v1/data/batches",
        headers=data.headers(READ),
    )
    assert listing.status_code == 200, listing.text
    payload = listing.json()
    assert payload["total"] == 3
    assert "读取行数 = 接收行数 + 隔离行数 + 去重行数" in payload["reconciliation"]
    by_id = {item["batch_id"]: item for item in payload["items"]}
    assert by_id["BATCH-SUP-1108-0830"]["status"] == "PARTIAL"
    assert by_id["BATCH-SUP-1108-0830"]["status_label"] == "部分失败"
    assert by_id["BATCH-SUP-1108-0830"]["quarantined"] == 5

    filtered = data.client.get(
        "/api/v1/data/batches",
        params={"status": "PARTIAL"},
        headers=data.headers(READ),
    )
    assert filtered.status_code == 200, filtered.text
    assert [item["batch_id"] for item in filtered.json()["items"]] == [
        "BATCH-SUP-1108-0830"
    ]

    by_source = data.client.get(
        "/api/v1/data/batches",
        params={"source_id": "SRC-INV"},
        headers=data.headers(READ),
    )
    assert [item["batch_id"] for item in by_source.json()["items"]] == [
        "BATCH-INV-1108-1010"
    ]

    detail = data.client.get(
        "/api/v1/data/batches/BATCH-SUP-1108-0830",
        headers=data.headers(READ),
    )
    assert detail.status_code == 200, detail.text
    view = detail.json()
    assert view["batch_id"] == "BATCH-SUP-1108-0830"
    assert view["source_name"] == "供应商资质档案"
    assert view["counts_reconciled"] is True
    assert len(view["steps"]) == 4
    assert len(view["evidence"]) == 1
    assert view["evidence"][0]["rule"] == "资质有效期"
    assert len(view["rejections"]) == 1
    assert view["rejections"][0]["field"] == "license_expiry"

    missing = data.client.get(
        "/api/v1/data/batches/BATCH-UNKNOWN",
        headers=data.headers(READ),
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "DATA_RESOURCE_UNAVAILABLE"


def test_register_batch_counts_and_idempotency(data: Any) -> None:
    body: dict[str, object] = {
        "batch_id": "BATCH-OMS-1108-0955",
        "source_id": "SRC-OMS",
        "mode": "增量",
        "read": 1240,
        "accepted": 1240,
        "quarantined": 0,
        "deduplicated": 0,
        "status": "SUCCEEDED",
        "started_at": "2026-11-08T01:55:00Z",
        "finished_at": "2026-11-08T01:55:30Z",
        "watermark": "2026-11-08 09:55:00",
        "partition_key": "default",
        "reason": "按源水位增量接收",
        "run_id": None,
        "parent_batch_id": None,
        "evidence": [],
        "rejections": [],
    }
    created = data.client.post(
        "/api/v1/data/batches",
        json=body,
        headers=data.headers(WRITE, key="FR28-BATCH-001"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["batch_id"] == "BATCH-OMS-1108-0955"
    assert view["status_label"] == "完成"

    replay = data.client.post(
        "/api/v1/data/batches",
        json=body,
        headers=data.headers(WRITE, key="FR28-BATCH-001"),
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["batch_id"] == view["batch_id"]

    unreconciled = data.client.post(
        "/api/v1/data/batches",
        json={**body, "batch_id": "BATCH-BAD", "accepted": 100},
        headers=data.headers(WRITE, key="FR28-BATCH-BAD"),
    )
    assert unreconciled.status_code == 422
    assert unreconciled.json()["code"] == "DATA_COUNTS_UNRECONCILED"


def test_register_batch_denied(data: Any) -> None:
    denied = data.client.post(
        "/api/v1/data/batches",
        json={
            "batch_id": "BATCH-DENIED",
            "source_id": "SRC-OMS",
            "mode": "全量",
            "read": 1,
            "accepted": 1,
            "quarantined": 0,
            "deduplicated": 0,
            "status": "SUCCEEDED",
            "started_at": "2026-11-08T01:00:00Z",
            "finished_at": "2026-11-08T01:00:01Z",
            "watermark": "now",
            "partition_key": "default",
            "reason": "x",
            "run_id": None,
            "parent_batch_id": None,
            "evidence": [],
            "rejections": [],
        },
        headers=data.headers(READ, key="FR28-BATCH-DENIED"),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "DATA_SCOPE_DENIED"


def test_resume_uses_verified_checkpoint_and_replay_keeps_source_totals(data: Any) -> None:
    partition = "SIMULATED-checkpoint"
    body = {
        "batch_id": "BATCH-CHECKPOINT-01",
        "source_id": "SRC-OMS",
        "mode": "增量",
        "read": 4,
        "accepted": 4,
        "quarantined": 0,
        "deduplicated": 0,
        "status": "SUCCEEDED",
        "started_at": "2026-11-08T01:55:00Z",
        "finished_at": "2026-11-08T01:55:30Z",
        "watermark": "oms:01",
        "partition_key": partition,
        "reason": "按来源水位核验本批",
    }

    def submit(batch_id: str, **fields: object) -> Any:
        return data.client.post(
            "/api/v1/data/batches",
            json={**body, "batch_id": batch_id, **fields},
            headers=data.headers(WRITE, key=batch_id),
        )

    def checkpoint() -> tuple[str, str, int]:
        with data.engine.connect() as connection:
            scope = {
                "environment": str(data.environment_id),
                "organization": str(data.organization_id),
            }
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                scope,
            )
            cursor, batch, version = connection.execute(
                text(
                    "SELECT cursor_ref, batch_id, version FROM data.sync_checkpoint "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND source_id='SRC-OMS' AND partition_key=:partition"
                ),
                {**scope, "partition": partition},
            ).one()
        return cursor, batch, version

    def source() -> dict[str, Any]:
        response = data.client.get(
            "/api/v1/data/sources/SRC-OMS", headers=data.headers({"source_connection.read"})
        )
        assert response.status_code == 200, response.text
        return response.json()

    barrier = Barrier(2)

    def submit_original() -> Any:
        barrier.wait(timeout=10)
        return submit("BATCH-CHECKPOINT-01")

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(submit_original)
        second = workers.submit(submit_original)
        original, duplicate = first.result(timeout=15), second.result(timeout=15)
    assert original.status_code == 201, original.text
    assert duplicate.status_code == 201, duplicate.text
    assert duplicate.json() == original.json()
    conflict = submit("BATCH-CHECKPOINT-01", reason="更换同键原始依据")
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    verified = ("oms:01", "BATCH-CHECKPOINT-01", 1)
    assert checkpoint() == verified

    for status in ("PARTIAL", "QUALITY_QUARANTINED", "SCHEMA_BLOCKED", "FAILED", "RUNNING"):
        batch_id = f"BATCH-CHECKPOINT-{status}"
        response = submit(batch_id, status=status, watermark="oms:02", accepted=0, quarantined=4)
        assert response.status_code == 201, response.text
        assert response.json()["status"] == status
        assert checkpoint() == verified

    previous = source()
    for index, parent in enumerate((None, "BATCH-MISSING", "BATCH-INV-1108-1010")):
        rejected = submit(
            f"BATCH-CHECKPOINT-INVALID-{index}", mode="定向重放", parent_batch_id=parent
        )
        assert rejected.status_code == (422 if parent is None else 404), rejected.text

    replay = submit(
        "BATCH-CHECKPOINT-REPLAY",
        mode="定向重放",
        parent_batch_id="BATCH-CHECKPOINT-01",
        watermark="oms:02",
        evidence=[
            {
                "rule": "原批次复核",
                "target": "原订单编号",
                "expected": "与原批次一致",
                "handling": "逐行核验原订单编号",
                "state": "已核验",
            }
        ],
    )
    assert replay.status_code == 201, replay.text
    stored = data.client.get(
        "/api/v1/data/batches/BATCH-CHECKPOINT-REPLAY", headers=data.headers(READ)
    )
    assert stored.status_code == 200, stored.text
    assert stored.json()["parent_batch_id"] == "BATCH-CHECKPOINT-01"
    assert stored.json()["accepted"] == 4
    assert stored.json()["evidence"][0]["state"] == "已核验"
    assert checkpoint() == verified
    assert source() == previous

    recovered = submit("BATCH-CHECKPOINT-02", status="DELAY_RECOVERED", watermark="oms:02")
    assert recovered.status_code == 201, recovered.text
    assert checkpoint() == ("oms:02", "BATCH-CHECKPOINT-02", 2)
    assert source()["read_count"] == previous["read_count"] + 4

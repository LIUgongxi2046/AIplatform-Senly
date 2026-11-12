import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from senly.contracts.registry import SchemaRegistry
from senly.runtime.delivery import InboxProjection, OutboxRelay
from senly.runtime.errors import CursorUnavailable
from senly.runtime.messages import MessageWriter
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.stream import StreamStore
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_runtime_queue import seed_job

CONTENT_SCHEMA = "urn:senly:lld:shared:1.0.0#/$defs/MessageContent"
MESSAGE_SCHEMA = "urn:senly:lld:shared:1.0.0#/$defs/MessageResult"


def storage_scenario(retention: timedelta = timedelta(hours=1)):
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    values = seed_job(engine)
    scope = RunScope(values["environment_id"], values["organization_id"], values["run_id"])
    root = Path(__file__).parents[3]
    documents = [
        json.loads((root / "design/lld" / name).read_text())
        for name in [
            "shared.schema.json",
            "core.schema.json",
            "runtime.schema.json",
            "tools.schema.json",
            "metering.schema.json",
        ]
    ]
    registry = SchemaRegistry(documents[0], documents[1:])
    results = ResultStore(registry, {CONTENT_SCHEMA: "1.0.0", MESSAGE_SCHEMA: "1.0.0"})
    stream = StreamStore(engine, results, retention)
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE runtime.run SET business_state=:business WHERE run_id=:run_id").bindparams(
                bindparam("business", type_=JSONB)
            ),
            {
                "run_id": scope.run_id,
                "business": {
                    "authority": "NOT_APPLICABLE",
                    "object_id": None,
                    "state": None,
                    "version": None,
                    "evidence_refs": [],
                    "not_applicable_reason": "SIMULATED持久恢复验证",
                },
            },
        )
        stream.initialize(connection, scope)
    return engine, scope, results, stream


def save_message(
    connection: Connection,
    results: ResultStore,
    scope: RunScope,
    version: int = 1,
    message_id: UUID | None = None,
) -> tuple[UUID, UUID]:
    message_id = message_id if message_id is not None else uuid4()
    content_ref, result_ref = uuid4(), uuid4()
    results.save(
        connection,
        scope,
        result_ref=content_ref,
        resource_type="message_content",
        object_id=message_id,
        version=version,
        schema_id=CONTENT_SCHEMA,
        schema_version="1.0.0",
        content={
            "schema_version": "1.0.0",
            **{key: str(value) for key, value in scope.parameters().items()},
            "message_id": str(message_id),
            "message_version": str(version),
            "text": "SIMULATED累计正文",
            "next_part_index": 1,
        },
    )
    results.save(
        connection,
        scope,
        result_ref=result_ref,
        resource_type="message",
        object_id=message_id,
        version=version,
        schema_id=MESSAGE_SCHEMA,
        schema_version="1.0.0",
        content={
            "schema_version": "1.0.0",
            "message_id": str(message_id),
            "status": "Completed",
            "content_ref": str(content_ref),
            "reference_ids": [],
            "verified": True,
            "summary": "SIMULATED",
            "next_part_index": 1,
        },
    )
    return content_ref, result_ref


def test_missing_immutable_result_is_explicitly_unavailable() -> None:
    engine, scope, results, _ = storage_scenario()
    with engine.begin() as connection, pytest.raises(LookupError):
        results.read(connection, scope, uuid4())
    engine.dispose()


def test_immutable_result_rereads_and_database_refuses_update() -> None:
    engine, scope, results, _ = storage_scenario()
    with engine.begin() as connection:
        content_ref, result_ref = save_message(connection, results, scope)
    engine.dispose()
    with engine.begin() as connection:
        result = results.read(connection, scope, result_ref)
        assert result.content["content_ref"] == str(content_ref)
        body = results.read(connection, scope, content_ref)
        assert body.content["text"] == "SIMULATED累计正文"
        with pytest.raises(LookupError):
            results.read(
                connection, RunScope(scope.environment_id, uuid4(), scope.run_id), result_ref
            )
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(
            text("UPDATE runtime.result SET content='{}'::jsonb WHERE result_ref=:ref"),
            {"ref": result_ref},
        )
    engine.dispose()


def test_snapshot_event_and_resource_are_at_same_watermark() -> None:
    engine, scope, results, stream = storage_scenario()
    with engine.begin() as connection:
        initial = stream.snapshot(connection, scope)
        _, result_ref = save_message(connection, results, scope)
        event = stream.publish(connection, scope, "message.completed", result_ref=result_ref)
    engine.dispose()
    with engine.begin() as connection:
        snapshot = stream.snapshot(connection, scope)
        assert snapshot.run.snapshot_sequence == event.sequence == "1"
        assert snapshot.run.cursor == event.cursor
        assert snapshot.resources[0].result_ref == str(result_ref)
        events = stream.events(connection, scope, UUID(initial.run.cursor))
        assert [entry.event_id for entry in events] == [event.event_id]
        assert stream.events(connection, scope, UUID(event.cursor)) == []
    engine.dispose()


def test_inbox_duplicate_delivery_has_one_projection() -> None:
    engine, scope, results, stream = storage_scenario()
    with engine.begin() as connection:
        _, result_ref = save_message(connection, results, scope)
        stream.publish(connection, scope, "message.completed", result_ref=result_ref)
    relay = OutboxRelay(engine)
    delivery = relay.claim(scope, uuid4(), 60)
    assert delivery is not None
    consumer = InboxProjection(engine, "SIMULATED-result-consumer")
    assert consumer.consume(delivery) is True
    assert consumer.consume(delivery) is False
    relay.acknowledge(delivery)
    assert relay.claim(scope, uuid4(), 60) is None
    engine.dispose()


def test_confirmation_loss_redelivers_original_event_and_rejects_old_fence() -> None:
    engine, scope, results, stream = storage_scenario()
    with engine.begin() as connection:
        _, result_ref = save_message(connection, results, scope)
        stream.publish(connection, scope, "message.completed", result_ref=result_ref)
    relay = OutboxRelay(engine)
    first = relay.claim(scope, uuid4(), 1)
    assert first is not None
    consumer = InboxProjection(engine, "SIMULATED-confirmation-loss")
    assert consumer.consume(first) is True
    time.sleep(1.05)
    second = relay.claim(scope, uuid4(), 60)
    assert second is not None
    assert second.event_id == first.event_id
    assert second.fence == first.fence + 1
    with pytest.raises(ValueError):
        relay.acknowledge(first)
    assert consumer.consume(second) is False
    relay.acknowledge(second)
    assert relay.claim(scope, uuid4(), 60) is None
    engine.dispose()


def test_out_of_order_and_concurrent_delivery_keep_latest_resource() -> None:
    engine, scope, results, stream = storage_scenario()
    message_id = uuid4()
    with engine.begin() as connection:
        _, older = save_message(connection, results, scope, 1, message_id)
        stream.publish(connection, scope, "message.completed", result_ref=older)
    with engine.begin() as connection:
        _, latest = save_message(connection, results, scope, 2, message_id)
        stream.publish(connection, scope, "message.completed", result_ref=latest)
    relay = OutboxRelay(engine)
    first = relay.claim(scope, uuid4(), 60)
    second = relay.claim(scope, uuid4(), 60)
    assert first is not None and second is not None
    consumer = InboxProjection(engine, "SIMULATED-concurrent-consumer")
    with ThreadPoolExecutor(max_workers=4) as executor:
        outcomes = list(executor.map(consumer.consume, [second] * 4))
    assert outcomes.count(True) == 1
    assert consumer.consume(first) is False
    with engine.connect() as connection:
        projection = connection.execute(
            text(
                "SELECT version,result_ref FROM runtime.consumer_projection "
                "WHERE run_id=:run AND consumer=:consumer"
            ),
            {"run": scope.run_id, "consumer": consumer.consumer},
        ).one()
    assert projection == (2, latest)
    relay.acknowledge(first)
    relay.acknowledge(second)
    engine.dispose()


def test_expired_position_requires_fresh_snapshot_without_changing_run_version() -> None:
    engine, scope, _, stream = storage_scenario(timedelta(milliseconds=100))
    with engine.begin() as connection:
        original = stream.snapshot(connection, scope)
    time.sleep(0.15)
    with engine.begin() as connection, pytest.raises(CursorUnavailable):
        stream.position(connection, scope, UUID(original.run.cursor))
    with engine.begin() as connection:
        current = stream.snapshot(connection, scope)
        assert current.run.cursor != original.run.cursor
        assert current.run.version == original.run.version
        assert current.run.snapshot_sequence == original.run.snapshot_sequence
        assert stream.events(connection, scope, UUID(current.run.cursor)) == []
    engine.dispose()


def test_stream_reader_and_writer_share_run_then_watermark_lock_order() -> None:
    engine, scope, _, stream = storage_scenario()
    with engine.begin() as connection:
        initial = stream.snapshot(connection, scope)
    message_id = uuid4()

    def write_messages() -> None:
        writer = MessageWriter(stream)
        for index in range(10):
            with engine.begin() as connection:
                current = stream.snapshot(connection, scope)
            writer.append(scope, message_id, index, "SIMULATED并发增量", int(current.run.version))

    def read_messages() -> list[int]:
        cursor = UUID(initial.run.cursor)
        sequences: list[int] = []
        for _ in range(10):
            with engine.begin() as connection:
                events = stream.events(connection, scope, cursor)
                snapshot = stream.snapshot(connection, scope)
                if events:
                    assert events[-1].sequence == snapshot.run.snapshot_sequence
                    cursor = UUID(events[-1].cursor)
                    sequences.extend(int(event.sequence) for event in events)
        return sequences

    with ThreadPoolExecutor(max_workers=2) as executor:
        writer = executor.submit(write_messages)
        reader = executor.submit(read_messages)
        writer.result(timeout=15)
        sequences = reader.result(timeout=15)
    assert sequences == sorted(set(sequences))
    with engine.begin() as connection:
        final = stream.snapshot(connection, scope)
        assert final.run.snapshot_sequence == "10"
        assert len(stream.events(connection, scope, UUID(initial.run.cursor))) == 10
    engine.dispose()

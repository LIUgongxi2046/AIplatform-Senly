from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine

from senly.contracts.models import MessageResult, RunSnapshot, RunView, StreamEvent

from .errors import CursorUnavailable
from .results import ResultStore, RunScope, set_scope


class StreamStore:
    def __init__(self, engine: Engine, results: ResultStore, retention: timedelta) -> None:
        if retention.total_seconds() <= 0:
            raise ValueError("事件保留期限必须明确且大于零")
        self.engine = engine
        self.results = results
        self.retention = retention

    def locked_run(self, connection: Connection, scope: RunScope) -> dict[str, Any]:
        set_scope(connection, scope)
        run = (
            connection.execute(
                text(
                    "SELECT * FROM runtime.run WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id FOR UPDATE"
                ),
                scope.parameters(),
            )
            .mappings()
            .one_or_none()
        )
        if run is None:
            raise LookupError("当前范围没有对应Run")
        return dict(run)

    def initialize(self, connection: Connection, scope: RunScope) -> None:
        self.locked_run(connection, scope)
        connection.execute(
            text(
                "INSERT INTO runtime.stream_head(environment_id,organization_id,run_id,sequence,"
                "cursor,expires_at) VALUES(:environment_id,:organization_id,:run_id,"
                "0,:cursor,:expires) "
                "ON CONFLICT DO NOTHING"
            ),
            {
                **scope.parameters(),
                "cursor": uuid4(),
                "expires": datetime.now(UTC) + self.retention,
            },
        )
        head = self._head(connection, scope)
        self._save_cursor(connection, scope, head["cursor"], head["sequence"], head["expires_at"])

    def _save_cursor(
        self,
        connection: Connection,
        scope: RunScope,
        cursor: UUID,
        sequence: int,
        expires: datetime,
    ) -> None:
        connection.execute(
            text(
                "INSERT INTO runtime.stream_cursor(environment_id,organization_id,run_id,cursor,"
                "sequence,expires_at) VALUES(:environment_id,:organization_id,:run_id,:cursor,"
                ":sequence,:expires) ON CONFLICT DO NOTHING"
            ),
            {**scope.parameters(), "cursor": cursor, "sequence": sequence, "expires": expires},
        )

    def _head(self, connection: Connection, scope: RunScope) -> dict[str, Any]:
        head = (
            connection.execute(
                text(
                    "SELECT * FROM runtime.stream_head WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id FOR UPDATE"
                ),
                scope.parameters(),
            )
            .mappings()
            .one_or_none()
        )
        if head is None:
            raise LookupError("当前Run尚未建立持久事件水位")
        return dict(head)

    def _view(self, row: dict[str, Any], head: dict[str, Any]) -> RunView:
        if row["business_state"] is None:
            raise LookupError("当前Run尚未具备完整业务状态投影")
        payload = {
            **{
                key: str(row[key])
                for key in (
                    "run_id",
                    "environment_id",
                    "organization_id",
                    "initiator_id",
                    "manifest_id",
                )
            },
            "version": str(row["version"]),
            "execution_state": row["status"],
            "business_state": row["business_state"],
            "metering_state": row["metering_state"],
            "audit_state": row["audit_state"],
            "snapshot_sequence": str(head["sequence"]),
            "cursor": str(head["cursor"]),
            "created_at": row["created_at"].isoformat(),
            "deadline_at": row["deadline_at"].isoformat(),
            "resumed_from_run_id": str(row["resumed_from_run_id"])
            if row["resumed_from_run_id"]
            else None,
        }
        return self.results.registry.decode("RunView", payload, RunView)

    def snapshot(self, connection: Connection, scope: RunScope) -> RunSnapshot:
        run = self.locked_run(connection, scope)
        head = self._head(connection, scope)
        if head["expires_at"] <= datetime.now(UTC):
            head.update(cursor=uuid4(), expires_at=datetime.now(UTC) + self.retention)
            connection.execute(
                text(
                    "UPDATE runtime.stream_head SET cursor=:cursor,expires_at=:expires_at "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id"
                ),
                {**scope.parameters(), "cursor": head["cursor"], "expires_at": head["expires_at"]},
            )
            self._save_cursor(
                connection, scope, head["cursor"], head["sequence"], head["expires_at"]
            )
        pointers = (
            connection.execute(
                text(
                    "SELECT object_id,resource_type,version,result_ref "
                    "FROM runtime.resource_projection "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id ORDER BY resource_type,object_id"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        )
        resources = [
            {key: str(row[key]) for key in ("object_id", "resource_type", "version", "result_ref")}
            for row in pointers
        ]
        payload: dict[str, Any] = {
            "run": self._view(run, head).model_dump(mode="json"),
            "resources": resources,
        }
        return self.results.registry.decode("RunSnapshot", payload, RunSnapshot)

    def read_view(self, connection: Connection, scope: RunScope) -> RunView:
        set_scope(connection, scope)
        row = connection.execute(text("""
            SELECT r.*,h.sequence,h.cursor,h.expires_at AS cursor_expires_at FROM runtime.run r
            JOIN runtime.stream_head h USING(environment_id,organization_id,run_id)
            WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
              AND r.run_id=:run_id
        """), scope.parameters()).mappings().one_or_none()
        if row is None:
            raise LookupError("当前范围没有完整的运行摘要")
        if row["cursor_expires_at"] <= datetime.now(UTC):
            return self.snapshot(connection, scope).run
        data = dict(row)
        return self._view(data, data)

    def publish(
        self,
        connection: Connection,
        scope: RunScope,
        event_type: str,
        *,
        result_ref: UUID | None = None,
        delta: dict[str, Any] | None = None,
    ) -> StreamEvent:
        result = self.results.row(connection, scope, result_ref) if result_ref is not None else None
        if result is not None and result["resource_type"] in {"message_content", "step_output"}:
            raise ValueError("内部结果不能直接发布为资源事件")
        run = self.locked_run(connection, scope)
        head = self._head(connection, scope)
        run["version"] = connection.execute(
            text(
                "UPDATE runtime.run SET version=version+1 WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id RETURNING version"
            ),
            scope.parameters(),
        ).scalar_one()
        sequence = head["sequence"] + 1
        cursor, event_id = uuid4(), uuid4()
        now = datetime.now(UTC)
        new_head = {"sequence": sequence, "cursor": cursor}
        data: dict[str, Any]
        aggregate_version = run["version"]
        if result is not None:
            previous = connection.execute(
                text(
                    "SELECT version FROM runtime.resource_projection "
                    "WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id "
                    "AND resource_type=:resource_type AND object_id=:object_id"
                ),
                {**scope.parameters(), **result},
            ).scalar_one_or_none()
            if previous is not None and previous >= result["version"]:
                raise ValueError("资源事件版本必须严格增加")
            data = {
                "kind": "resource_changed",
                "object_id": str(result["object_id"]),
                "resource_type": result["resource_type"],
                "version": str(result["version"]),
                "result_ref": str(result_ref),
            }
            connection.execute(
                text(
                    "INSERT INTO runtime.resource_projection(environment_id,organization_id,run_id,"
                    "resource_type,object_id,version,result_ref,sequence) VALUES(:environment_id,"
                    ":organization_id,:run_id,:resource_type,:object_id,:version,"
                    ":result_ref,:sequence) "
                    "ON CONFLICT(environment_id,organization_id,run_id,resource_type,object_id) "
                    "DO UPDATE SET version=EXCLUDED.version,result_ref=EXCLUDED.result_ref,"
                    "sequence=EXCLUDED.sequence"
                ),
                {**scope.parameters(), **result, "sequence": sequence},
            )
            if delta is not None:
                if delta.get("message_id") != str(result["object_id"]):
                    raise ValueError("消息增量与资源对象不一致")
                data = delta
        elif delta is not None:
            data = delta
        else:
            data = {"kind": "snapshot", "run": self._view(run, new_head).model_dump(mode="json")}
        payload: dict[str, JsonValue] = {
            "schema_version": "1.0.0",
            "event_id": str(event_id),
            "event_type": event_type,
            **{key: str(value) for key, value in scope.parameters().items()},
            "sequence": str(sequence),
            "cursor": str(cursor),
            "aggregate_version": str(aggregate_version),
            "occurred_at": now.isoformat(),
            "data": data,
        }
        event = self.results.registry.decode("StreamEvent", payload, StreamEvent)
        if result_ref is not None and event_type in {
            "step.started",
            "step.waiting",
            "step.updated",
        }:
            controlled = self.results.read(connection, scope, result_ref)
            self.results.registry.decode_step_event_result(
                event, controlled.model_dump(mode="json")
            )
        if result_ref is not None and event_type in {"message.updated", "message.completed"}:
            controlled = self.results.read(connection, scope, result_ref)
            message = MessageResult.model_validate(controlled.content)
            body = self.results.read(connection, scope, UUID(message.content_ref))
            self.results.registry.decode_message_event_result(
                event,
                controlled.model_dump(mode="json"),
                content_payload=body.model_dump(mode="json"),
            )
        values = {
            **scope.parameters(),
            "sequence": sequence,
            "cursor": cursor,
            "event_id": event_id,
            "event": event.model_dump(mode="json"),
            "expires": now + self.retention,
            "version": aggregate_version,
            "event_type": event_type,
        }
        connection.execute(
            text(
                "INSERT INTO runtime.stream_event(event_id,environment_id,organization_id,run_id,"
                "sequence,cursor,event,expires_at) VALUES(:event_id,:environment_id,"
                ":organization_id,"
                ":run_id,:sequence,:cursor,:event,:expires)"
            ).bindparams(bindparam("event", type_=JSONB)),
            values,
        )
        connection.execute(
            text(
                "UPDATE runtime.stream_head SET sequence=:sequence,cursor=:cursor,"
                "expires_at=:expires WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id"
            ),
            values,
        )
        self._save_cursor(connection, scope, cursor, sequence, now + self.retention)
        connection.execute(
            text(
                "INSERT INTO runtime.outbox(event_id,environment_id,organization_id,aggregate_id,"
                "aggregate_version,event_type,schema_version,payload_ref) VALUES(:event_id,"
                ":environment_id,:organization_id,:run_id,:version,:event_type,'1.0.0',:event_id)"
            ),
            values,
        )
        return event

    def position(self, connection: Connection, scope: RunScope, cursor: UUID) -> int:
        self.locked_run(connection, scope)
        head = self._head(connection, scope)
        if head["cursor"] == cursor and head["expires_at"] > datetime.now(UTC):
            return head["sequence"]
        row = connection.execute(
            text(
                "SELECT sequence FROM runtime.stream_cursor "
                "WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id AND cursor=:cursor "
                "AND expires_at>statement_timestamp()"
            ),
            {**scope.parameters(), "cursor": cursor},
        ).scalar_one_or_none()
        if row is None:
            raise CursorUnavailable("事件游标已经过期或不属于当前Run")
        return row

    def events(self, connection: Connection, scope: RunScope, cursor: UUID) -> list[StreamEvent]:
        sequence = self.position(connection, scope, cursor)
        rows = (
            connection.execute(
                text(
                    "SELECT sequence,event,expires_at FROM runtime.stream_event "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND sequence>:sequence ORDER BY sequence LIMIT 100"
                ),
                {**scope.parameters(), "sequence": sequence},
            )
            .mappings()
            .all()
        )
        if any(
            row["sequence"] != sequence + index or row["expires_at"] <= datetime.now(UTC)
            for index, row in enumerate(rows, start=1)
        ):
            raise CursorUnavailable("事件序号存在空缺，需要重新读取快照")
        head = self._head(connection, scope)
        if not rows and sequence < head["sequence"]:
            raise CursorUnavailable("持久事件尚未覆盖当前水位，需要重新读取快照")
        return [
            self.results.registry.decode("StreamEvent", row["event"], StreamEvent) for row in rows
        ]

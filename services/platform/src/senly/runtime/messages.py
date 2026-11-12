from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from .lifecycle import TERMINAL_STATES
from .results import RunScope
from .stream import StreamStore


class MessageWriter:
    def __init__(self, stream: StreamStore) -> None:
        self.stream = stream
        self.engine = stream.engine
        self.results = stream.results

    def current(
        self, connection: Connection, scope: RunScope, message_id: UUID
    ) -> dict[str, Any] | None:
        row = (
            connection.execute(
                text(
                    "SELECT r.* FROM runtime.resource_projection p JOIN runtime.result r "
                    "ON r.environment_id=p.environment_id AND r.organization_id=p.organization_id "
                    "AND r.result_ref=p.result_ref WHERE p.environment_id=:environment_id "
                    "AND p.organization_id=:organization_id AND p.run_id=:run_id "
                    "AND p.resource_type='message' AND p.object_id=:message_id"
                ),
                {**scope.parameters(), "message_id": message_id},
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    def save(
        self,
        connection: Connection,
        scope: RunScope,
        message_id: UUID,
        *,
        version: int,
        text_content: str,
        next_part_index: int,
        status: str,
        reference_ids: list[UUID],
        summary: str | None,
    ) -> UUID:
        body_ref, message_ref = uuid4(), uuid4()
        self.results.save(
            connection,
            scope,
            result_ref=body_ref,
            resource_type="message_content",
            object_id=message_id,
            version=version,
            schema_id="urn:senly:lld:shared:1.0.0#/$defs/MessageContent",
            schema_version="1.0.0",
            content={
                "schema_version": "1.0.0",
                **{key: str(value) for key, value in scope.parameters().items()},
                "message_id": str(message_id),
                "message_version": str(version),
                "text": text_content,
                "next_part_index": next_part_index,
            },
        )
        self.results.save(
            connection,
            scope,
            result_ref=message_ref,
            resource_type="message",
            object_id=message_id,
            version=version,
            schema_id="urn:senly:lld:shared:1.0.0#/$defs/MessageResult",
            schema_version="1.0.0",
            content={
                "schema_version": "1.0.0",
                "message_id": str(message_id),
                "status": status,
                "content_ref": str(body_ref),
                "reference_ids": [str(value) for value in reference_ids],
                "verified": status == "Completed",
                "summary": summary,
                "next_part_index": next_part_index,
            },
        )
        return message_ref

    def append(
        self,
        scope: RunScope,
        message_id: UUID,
        part_index: int,
        delta: str,
        expected_run_version: int,
    ) -> UUID:
        if part_index < 0 or not delta:
            raise ValueError("消息增量位置或内容无效")
        with self.engine.begin() as connection:
            run = self.stream.locked_run(connection, scope)
            if run["status"] in TERMINAL_STATES or run["status"] != "Running":
                raise ValueError("当前Run不接受新增消息")
            if run["deadline_at"] <= datetime.now(UTC):
                raise ValueError("当前Run已经超过有效期")
            if run["version"] != expected_run_version:
                raise ValueError("Run版本已经变化")
            previous = self.current(connection, scope, message_id)
            version, prior_text, next_part = 1, "", 0
            if previous is not None:
                if previous["content"]["status"] != "Streaming":
                    raise ValueError("当前消息已经结束")
                body = self.results.row(connection, scope, UUID(previous["content"]["content_ref"]))
                prior_text = body["content"]["text"]
                next_part = body["content"]["next_part_index"]
                version = previous["version"] + 1
            if next_part != part_index:
                raise ValueError("消息增量序号存在重复或空缺")
            message_ref = self.save(
                connection,
                scope,
                message_id,
                version=version,
                text_content=prior_text + delta,
                next_part_index=part_index + 1,
                status="Streaming",
                reference_ids=[],
                summary=None,
            )
            event = self.stream.publish(
                connection,
                scope,
                "message.delta",
                result_ref=message_ref,
                delta={
                    "kind": "delta",
                    "message_id": str(message_id),
                    "part_index": part_index,
                    "delta": delta,
                },
            )
            return event.event_id

    def complete(
        self,
        scope: RunScope,
        message_id: UUID,
        expected_content_ref: UUID,
        expected_run_version: int,
        summary: str,
        reference_ids: list[UUID],
        verify: Callable[[RunScope, UUID, UUID, list[UUID]], bool],
    ) -> UUID:
        if verify(scope, message_id, expected_content_ref, reference_ids) is not True:
            raise PermissionError("消息全文及引用尚未完成核验")
        with self.engine.begin() as connection:
            run = self.stream.locked_run(connection, scope)
            if run["status"] != "Running" or run["version"] != expected_run_version:
                raise ValueError("当前Run执行资格或版本已经变化")
            if run["deadline_at"] <= datetime.now(UTC):
                raise ValueError("当前Run已经超过有效期")
            previous = self.current(connection, scope, message_id)
            if previous is None or previous["content"]["content_ref"] != str(expected_content_ref):
                raise ValueError("当前消息正文与原核验版本不一致")
            if previous["content"]["status"] != "Streaming":
                raise ValueError("当前消息已经结束")
            body = self.results.row(connection, scope, expected_content_ref)
            message_ref = self.save(
                connection,
                scope,
                message_id,
                version=previous["version"] + 1,
                text_content=body["content"]["text"],
                next_part_index=body["content"]["next_part_index"],
                status="Completed",
                reference_ids=reference_ids,
                summary=summary,
            )
            self.stream.publish(connection, scope, "message.completed", result_ref=message_ref)
            return message_ref

    def interrupt(self, connection: Connection, scope: RunScope) -> None:
        rows = (
            connection.execute(
                text(
                    "SELECT r.* FROM runtime.resource_projection p JOIN runtime.result r "
                    "ON r.environment_id=p.environment_id AND r.organization_id=p.organization_id "
                    "AND r.result_ref=p.result_ref WHERE p.environment_id=:environment_id "
                    "AND p.organization_id=:organization_id AND p.run_id=:run_id "
                    "AND p.resource_type='message' AND r.content->>'status'='Streaming'"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        )
        for row in rows:
            body = self.results.row(connection, scope, UUID(row["content"]["content_ref"]))
            reference = self.save(
                connection,
                scope,
                row["object_id"],
                version=row["version"] + 1,
                text_content=body["content"]["text"],
                next_part_index=body["content"]["next_part_index"],
                status="Interrupted",
                reference_ids=[],
                summary=None,
            )
            self.stream.publish(connection, scope, "message.updated", result_ref=reference)

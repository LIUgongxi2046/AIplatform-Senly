from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from senly.contracts.core_models import ControlledResult
from senly.contracts.registry import SchemaRegistry

HOOK_AUDIT_SCHEMA = "urn:senly:lld:governance-upgrade:1.8.0#/$defs/HookDecisionRecord"


@dataclass(frozen=True)
class RunScope:
    environment_id: UUID
    organization_id: UUID
    run_id: UUID

    def parameters(self) -> dict[str, UUID]:
        return {
            "environment_id": self.environment_id,
            "organization_id": self.organization_id,
            "run_id": self.run_id,
        }


def set_scope(connection: Connection, scope: RunScope) -> None:
    connection.execute(
        text(
            "SELECT set_config('senly.environment_id', :environment_id, true), "
            "set_config('senly.organization_id', :organization_id, true)"
        ),
        {
            "environment_id": str(scope.environment_id),
            "organization_id": str(scope.organization_id),
        },
    )


class ResultStore:
    def __init__(self, registry: SchemaRegistry, schema_versions: Mapping[str, str]) -> None:
        self.registry = registry
        self.schema_versions = dict(schema_versions)
        registry.require_schema_references(self.schema_versions)

    def _validate(
        self,
        scope: RunScope,
        object_id: UUID,
        version: int,
        schema_id: str,
        schema_version: str,
        content: JsonValue,
    ) -> None:
        if self.schema_versions.get(schema_id) != schema_version:
            raise ValueError("结果Schema版本没有在当前发布输入中登记")
        self.registry.validate_reference(schema_id, content)
        if not isinstance(content, dict):
            raise ValueError("运行资源结果必须提供具名字段")
        for key, value in scope.parameters().items():
            if key in content and content[key] != str(value):
                raise ValueError("结果与当前Run范围不一致")
        keys = ("message_id", "step_id", "reference_id", "action_id")
        if schema_id == HOOK_AUDIT_SCHEMA:
            keys = ("record_id",)
        for key in keys:
            if key in content and content[key] != str(object_id):
                raise ValueError("结果对象与当前资源不一致")
        for key in ("version", "message_version"):
            if key in content and content[key] != str(version):
                raise ValueError("结果版本与当前资源版本不一致")
        if schema_id == "urn:senly:lld:runtime:1.0.0#/$defs/StepResult":
            blockers = content["blockers"]
            if not isinstance(blockers, list):
                raise ValueError("步骤等待条件必须使用数组")
            for blocker in blockers:
                if not isinstance(blocker, dict):
                    raise ValueError("步骤等待条件必须使用具名字段")
                expected = {**scope.parameters(), "step_id": object_id}
                if any(blocker[key] != str(value) for key, value in expected.items()):
                    raise ValueError("步骤等待条件与当前Run及步骤范围不一致")

    def save(
        self,
        connection: Connection,
        scope: RunScope,
        *,
        result_ref: UUID,
        resource_type: str,
        object_id: UUID,
        version: int,
        schema_id: str,
        schema_version: str,
        content: JsonValue,
    ) -> ControlledResult:
        self._validate(scope, object_id, version, schema_id, schema_version, content)
        if schema_id == HOOK_AUDIT_SCHEMA and resource_type != "audit":
            raise ValueError("Hook 裁决需要审计资源类型")
        if version <= 0 or resource_type not in {
            "step",
            "step_output",
            "message",
            "message_content",
            "reference",
            "action",
            "usage",
            "audit",
        }:
            raise ValueError("结果资源或版本无效")
        set_scope(connection, scope)
        if resource_type == "step_output":
            step = connection.scalar(
                text(
                    "SELECT step_id FROM runtime.step WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id"
                ),
                {**scope.parameters(), "step_id": object_id},
            )
            if step is None:
                raise ValueError("步骤输出必须关联同一范围的原Run与Step")
        if resource_type == "message":
            if not isinstance(content, dict):
                raise ValueError("消息结果内容无效")
            body = self.row(connection, scope, UUID(str(content["content_ref"])))
            if (body["resource_type"], body["object_id"], body["version"]) != (
                "message_content",
                object_id,
                version,
            ) or body["content"]["next_part_index"] != content["next_part_index"]:
                raise ValueError("消息结果与累计正文版本不一致")
        values = {
            **scope.parameters(),
            "result_ref": result_ref,
            "resource_type": resource_type,
            "object_id": object_id,
            "version": version,
            "schema_id": schema_id,
            "schema_version": schema_version,
            "content": content,
        }
        statement = text(
            "INSERT INTO runtime.result (environment_id,organization_id,run_id,result_ref,"
            "resource_type,object_id,version,schema_id,schema_version,content) VALUES "
            "(:environment_id,:organization_id,:run_id,:result_ref,:resource_type,:object_id,"
            ":version,:schema_id,:schema_version,:content) "
            "ON CONFLICT(environment_id,organization_id,result_ref) DO NOTHING"
        ).bindparams(bindparam("content", type_=JSONB))
        connection.execute(statement, values)
        row = (
            connection.execute(
                text(
                    "SELECT * FROM runtime.result WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND result_ref=:result_ref"
                ),
                values,
            )
            .mappings()
            .one()
        )
        if any(row[key] != value for key, value in values.items()):
            raise ValueError("不可变结果引用已经绑定其他内容或范围")
        return self.read(connection, scope, result_ref)

    def read(self, connection: Connection, scope: RunScope, result_ref: UUID) -> ControlledResult:
        row = self.row(connection, scope, result_ref)
        self._validate(
            scope,
            row["object_id"],
            row["version"],
            row["schema_id"],
            row["schema_version"],
            row["content"],
        )
        envelope = {
            "result_ref": str(result_ref),
            "schema_id": row["schema_id"],
            "schema_version": row["schema_version"],
            "content": row["content"],
        }
        return self.registry.decode_result(
            envelope,
            result_ref=str(result_ref),
            schema_id=row["schema_id"],
            schema_version=row["schema_version"],
        )

    def row(self, connection: Connection, scope: RunScope, result_ref: UUID) -> dict[str, Any]:
        set_scope(connection, scope)
        row = (
            connection.execute(
                text(
                    "SELECT * FROM runtime.result WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id "
                    "AND result_ref=:result_ref"
                ),
                {**scope.parameters(), "result_ref": result_ref},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise LookupError("当前Run没有可用的原结果内容")
        return dict(row)

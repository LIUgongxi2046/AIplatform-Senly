from collections.abc import Callable
from dataclasses import dataclass
from typing import cast
from uuid import UUID, uuid5

from pydantic import BaseModel, JsonValue
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from senly.agent.tool_registry import AgentRole, AgentToolPublication, ToolRegistry
from senly.agent.workflow import WorkflowAgentToolCall
from senly.assets.errors import AssetFailure
from senly.contracts.catalog import ToolDefinition
from senly.identity.models import TrustedExecutionContext

from .queue import JobLease
from .results import RunScope


@dataclass(frozen=True)
class WorkflowReadTool:
    resource: Callable[[dict[str, JsonValue]], UUID]
    read: Callable[[Connection, TrustedExecutionContext, UUID], BaseModel]
    result_type: type[BaseModel]


class WorkflowTools:
    def __init__(
        self, registry: ToolRegistry, readers: dict[str, WorkflowReadTool],
        authorize: Callable[
            [Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext | None
        ],
    ) -> None:
        self.registry = registry
        self.readers = readers
        self.authorize = authorize

    def bind(self, identifiers: tuple[str, ...]) -> AgentToolPublication:
        if any(identifier not in self.readers for identifier in identifiers):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_TOOL_UNAVAILABLE", "当前环境缺少所配置的工具服务",
            )
        publication = self.registry.bind(AgentRole.EXECUTE, identifiers)
        if any(self.registry.resolve(publication, key).side_effect != "READ"
               for key in identifiers):
            raise AssetFailure(422, "DEBUG_WORKFLOW_TOOL_UNAVAILABLE", "当前工具未登记为只读工具")
        return publication

    def definition(
        self, publication: AgentToolPublication, proposed: WorkflowAgentToolCall,
    ) -> ToolDefinition | None:
        if proposed.tool_id not in publication.tool_ids or proposed.tool_id not in self.readers:
            return None
        tool = self.registry.resolve(publication, proposed.tool_id)
        if tool.side_effect != "READ" or not self.registry.accepts_input(tool, proposed.arguments):
            return None
        return tool

    def authority(
        self, connection: Connection, actor: TrustedExecutionContext, tool: ToolDefinition,
        proposal: WorkflowAgentToolCall, inputs: dict[str, JsonValue],
    ) -> TrustedExecutionContext | None:
        resource = self.readers[tool.tool_id].resource(proposal.arguments)
        if str(resource) not in inputs.values():
            return None
        return self.authorize(connection, actor, resource, tool.permission)

    def sources_current(
        self, connection: Connection, actor: TrustedExecutionContext,
        sources: list[tuple[ToolDefinition, WorkflowAgentToolCall]], inputs: dict[str, JsonValue],
    ) -> bool:
        return all(self.authority(connection, actor, tool, proposal, inputs) is not None
                   for tool, proposal in sources)

    def observe(
        self, connection: Connection, lease: JobLease, actor: TrustedExecutionContext,
        tool: ToolDefinition, proposal: WorkflowAgentToolCall, call_id: UUID, iteration: int,
    ) -> dict[str, JsonValue]:
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        reader = self.readers[tool.tool_id]
        observation_id = uuid5(lease.step_id, f"agent-tool/{iteration}")
        fields = {
            **scope.parameters(), "step_id": lease.step_id, "iteration": iteration,
            "observation_id": observation_id, "call_id": call_id,
            "tool_id": tool.tool_id, "arguments": proposal.arguments,
        }
        original = connection.execute(text("""
            SELECT step_id,iteration,observation_id,call_id,tool_id,arguments,result
            FROM runtime.workflow_tool_observation WHERE environment_id=:environment_id
              AND organization_id=:organization_id
              AND (call_id=:call_id
                   OR (run_id=:run_id AND step_id=:step_id AND iteration=:iteration))
        """), fields).mappings().one_or_none()
        if original is not None:
            observation_id = uuid5(original["step_id"], f"agent-tool/{iteration}")
            if original["observation_id"] != observation_id:
                raise PermissionError("原工具观察标识与所在步骤不一致")
            if any(original[key] != fields[key] for key in (
                "iteration", "call_id", "tool_id", "arguments",
            )):
                raise PermissionError("当前工具提案与原观察记录不一致")
            result = cast(dict[str, JsonValue], reader.result_type.model_validate(
                original["result"],
            ).model_dump(mode="json"))
        else:
            connection.execute(text("SELECT set_config('statement_timeout',:timeout,true)"), {
                "timeout": str(tool.timeout_ms),
            })
            model = reader.read(connection, actor, actor.resource_id)
            if not isinstance(model, reader.result_type):
                raise TypeError("工具返回类型与登记的结果类型不一致")
            result = cast(dict[str, JsonValue], model.model_dump(mode="json"))
            connection.execute(text("""
                INSERT INTO runtime.workflow_tool_observation
                    (environment_id,organization_id,run_id,step_id,iteration,observation_id,
                     call_id,tool_id,arguments,result)
                VALUES (:environment_id,:organization_id,:run_id,:step_id,:iteration,
                        :observation_id,:call_id,:tool_id,:arguments,:result)
            """).bindparams(bindparam("arguments", type_=JSONB), bindparam("result", type_=JSONB)),
            {
                **fields, "result": result,
            })
        self.registry.validate_result(tool, result)
        return {"tool_id": tool.tool_id, "result_ref": str(observation_id), "result": result}

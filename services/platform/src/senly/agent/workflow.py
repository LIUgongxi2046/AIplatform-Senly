import re
from dataclasses import dataclass
from typing import Annotated, Literal, cast
from uuid import UUID

from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter

from senly.assets.errors import AssetFailure


@dataclass(frozen=True)
class WorkflowAgent:
    instruction: str
    maximum_iterations: int
    tool_ids: tuple[str, ...]

    @classmethod
    def compile(cls, settings: dict[str, JsonValue]) -> "WorkflowAgent":
        instruction, tools, limit = (settings.get(key) for key in ("指令", "工具", "最大迭代"))
        if (
            settings.get("策略") != "Function Calling"
            or not isinstance(instruction, str) or not instruction.strip()
            or not isinstance(tools, str)
            or not re.fullmatch(r"[1-9][0-9]?[0-9]?", str(limit))
        ):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_AGENT_INVALID", "请检查 Agent 策略、指令和迭代次数",
            )
        tool_ids = tuple(value.strip() for value in tools.split(",")) if tools.strip() else ()
        if any(not re.fullmatch(r"[a-z][a-z0-9_]*", value) for value in tool_ids) or (
            len(set(tool_ids)) != len(tool_ids)
        ):
            raise AssetFailure(422, "DEBUG_WORKFLOW_AGENT_TOOLS_INVALID", "工具需要唯一的目录编号")
        return cls(instruction, int(str(limit)), tool_ids)


@dataclass(frozen=True)
class WorkflowPlanner:
    skills: tuple[tuple[UUID, str | None], ...]
    maximum_iterations: int
    memory: Literal["关闭", "会话范围"]

    @classmethod
    def compile(cls, settings: dict[str, JsonValue]) -> "WorkflowPlanner":
        limit = str(settings.get("最大迭代"))
        if (
            settings.get("策略") != "规划与执行"
            or not re.fullmatch(r"[1-9][0-9]?|100", limit) or int(limit) < 2
        ):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_AGENT_PLAN_INVALID", "请检查规划策略和迭代次数",
            )
        raw = settings.get("Skills")
        if not isinstance(raw, str) or not raw.strip():
            raise AssetFailure(422, "DEBUG_WORKFLOW_SKILL_INVALID", "请选择已发布的 Skill")
        skills: dict[UUID, str | None] = {}
        for value in raw.split(","):
            resource, _, version = value.strip().partition("@")
            if not re.fullmatch(
                r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", resource,
            ) or ("@" in value and not re.fullmatch(r"[1-9][0-9]*", version)):
                raise AssetFailure(422, "DEBUG_WORKFLOW_SKILL_INVALID", "请输入 Skill 编号及修订")
            skill_id = UUID(resource)
            if skill_id in skills:
                raise AssetFailure(422, "DEBUG_WORKFLOW_SKILL_INVALID", "Skill 编号需要唯一")
            skills[skill_id] = version or None
        memory = settings.get("记忆", "关闭")
        if memory not in ("关闭", "会话范围"):
            raise AssetFailure(422, "DEBUG_WORKFLOW_AGENT_MEMORY_INVALID", "请选择有效的记忆范围")
        return cls(tuple(skills.items()), int(limit), memory)


class WorkflowPlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    skill_id: UUID
    objective: Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]


class WorkflowPlanProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["plan"]
    steps: Annotated[list[WorkflowPlanStep], Field(min_length=1, max_length=99)]


AGENT_PLAN_SCHEMA = cast(dict[str, JsonValue], WorkflowPlanProposal.model_json_schema())
agent_plan_validator = cast(Validator, Draft202012Validator(
    AGENT_PLAN_SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER,
))


class WorkflowAgentToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["tool"]
    tool_id: str
    arguments: dict[str, JsonValue]


class WorkflowAgentAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["answer"]
    output: JsonValue


agent_decision = TypeAdapter(Annotated[
    WorkflowAgentToolCall | WorkflowAgentAnswer, Field(discriminator="kind"),
])
AGENT_DECISION_SCHEMA = cast(dict[str, JsonValue], agent_decision.json_schema())
agent_decision_validator = cast(Validator, Draft202012Validator(AGENT_DECISION_SCHEMA))

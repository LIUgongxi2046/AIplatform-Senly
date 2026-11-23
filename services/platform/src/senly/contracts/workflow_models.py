from typing import Annotated, Any, Literal, Self, cast
from uuid import UUID

from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

type WorkflowElementId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_:-]{1,120}$")]
type WorkflowLabel = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]
type WorkflowMode = Literal["Workflow", "Chatflow"]
type WorkflowVariableName = Annotated[
    str, Field(max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*$"),
]
type WorkflowNodeKind = Literal[
    "start", "trigger-schedule", "trigger-webhook", "trigger-plugin", "llm",
    "knowledge-retrieval", "knowledge-retrieval-v2", "agent", "agent-v2",
    "question-classifier", "parameter-extractor", "if-else", "iteration", "loop",
    "variable-aggregator", "variable-assigner", "assigner", "list-operator", "code",
    "template-transform", "document-extractor", "http-request", "tool", "human-input",
    "human-input-v2", "answer", "end", "datasource", "knowledge-index",
]


class WorkflowNode(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: WorkflowElementId
    kind: WorkflowNodeKind
    title: WorkflowLabel
    x: float
    y: float
    configuration: dict[str, Any] = Field(default_factory=dict)
    parent_id: WorkflowElementId | None = None
    failure_route: Literal["STOP", "ERROR_EDGE"] = "STOP"
    timeout_seconds: Annotated[int, Field(ge=1)] = 30
    max_iterations: Annotated[int, Field(ge=1, le=100)] | None = None
    concurrency: Annotated[int, Field(ge=1, le=20)] | None = None


class WorkflowEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: WorkflowElementId
    source_id: WorkflowElementId
    target_id: WorkflowElementId
    condition: WorkflowLabel


type WorkflowVariableScope = Literal["INPUT", "ENVIRONMENT", "SESSION", "SYSTEM"]
type WorkflowVariableType = Literal[
    "string", "number", "integer", "boolean", "object", "array", "array[string]", "secret", "llm",
]
WORKFLOW_SYSTEM_NAMESPACE = "sys"
WORKFLOW_SYSTEM_PURPOSES = {
    "user_id": "原任务发起员工",
    "run_id": "当前任务运行编号",
    "organization_id": "原任务所属组织",
    "application_id": "原任务所属应用",
    "session_id": "原任务所属会话",
}


class WorkflowVariable(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    name: WorkflowVariableName
    scope: WorkflowVariableScope
    type: WorkflowVariableType
    required: bool
    purpose: Annotated[str, Field(min_length=1, max_length=1000, pattern=r"\S")]
    default_value: JsonValue = None
    credential_ref: Annotated[
        str | None, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$"),
    ] = None

    def accepts(self, value: JsonValue) -> bool:
        if self.type == "secret":
            return False
        schema: dict[str, JsonValue]
        if self.type == "array[string]":
            schema = {"type": "array", "items": {"type": "string"}}
        elif self.type == "llm":
            schema = {"type": "string", "pattern": (
                r"^[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}@[1-9][0-9]*$"
            )}
        else:
            schema = {"type": self.type}
        return cast(Validator, Draft202012Validator(schema)).is_valid(value)

    @model_validator(mode="after")
    def validate_scope_and_default(self) -> Self:
        if self.name.startswith("sys.") or any(
            part in {"__proto__", "prototype", "constructor"} for part in self.name.split(".")
        ):
            raise ValueError("当前名称保留给运行环境")
        supplied_default = "default_value" in self.model_fields_set
        if self.type == "secret":
            if self.scope != "ENVIRONMENT" or supplied_default or self.credential_ref is None:
                raise ValueError("凭证变量需要环境作用域及凭证引用")
        elif self.credential_ref is not None:
            raise ValueError("仅凭证类型可以登记凭证引用")
        if self.scope == "SYSTEM" and (
            self.type != "string" or self.name not in WORKFLOW_SYSTEM_PURPOSES or supplied_default
        ):
            raise ValueError("系统变量需要登记的只读名称和类型")
        if self.type == "llm" and self.scope != "ENVIRONMENT":
            raise ValueError("模型变量需要环境作用域")
        if supplied_default and not self.accepts(self.default_value):
            raise ValueError("默认值与变量类型不一致")
        return self


class WorkflowGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nodes: Annotated[list[WorkflowNode], Field(max_length=500)]
    edges: Annotated[list[WorkflowEdge], Field(max_length=2000)]
    notes: list[Annotated[str, Field(min_length=1, max_length=2000, pattern=r"\S")]] = (
        Field(default_factory=list)
    )
    variables: Annotated[list[WorkflowVariable], Field(max_length=100)] = Field(
        default_factory=list[WorkflowVariable],
    )

    @model_validator(mode="after")
    def validate_variable_names(self) -> Self:
        if len({(item.scope, item.name) for item in self.variables}) != len(self.variables):
            raise ValueError("同一作用域内的变量名称需要唯一")
        return self


class ApplicationWorkflowInput(WorkflowGraph):
    mode: WorkflowMode | None = None


def workflow_system_variables(graph: WorkflowGraph | None) -> list[WorkflowVariable]:
    if graph is not None and any(node.id == WORKFLOW_SYSTEM_NAMESPACE for node in graph.nodes):
        return []
    return [
        WorkflowVariable(name=name, scope="SYSTEM", type="string", required=True, purpose=purpose)
        for name, purpose in WORKFLOW_SYSTEM_PURPOSES.items()
    ]


class ApplicationWorkflowView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    application_revision: str
    mode: WorkflowMode
    workflow_revision_ref: UUID | None
    asset_revision: str | None
    checksum: str | None
    workflow: WorkflowGraph | None
    system_variables: list[WorkflowVariable] = Field(default_factory=list[WorkflowVariable])

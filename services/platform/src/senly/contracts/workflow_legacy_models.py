from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    PrivateAttr,
    StrictBool,
    StrictInt,
    model_validator,
)

from .workflow_feature_models import ChatflowFeatures, LegacyChatflowFeatures
from .workflow_models import (
    WORKFLOW_SYSTEM_PURPOSES,
    WorkflowEdge,
    WorkflowElementId,
    WorkflowLabel,
    WorkflowMode,
    WorkflowNode,
    WorkflowNodeKind,
    WorkflowVariable,
    WorkflowVariableScope,
    WorkflowVariableType,
)
from .workflow_package_models import PACKAGE_CREDENTIAL_MARKER
from .workflow_trigger_models import LegacyTriggerDraft, WorkflowTriggerDrafts

type LegacyDependencyKind = Literal["tool", "model", "knowledge", "skill", "credential"]
type LegacyPackageVersion = Literal["1.0", "2.0"] | Annotated[StrictInt, Field(ge=1, le=2)]


class LegacyGraphText(BaseModel):
    value: WorkflowLabel


class LegacyNodeProperties(BaseModel):
    kind: WorkflowNodeKind
    config: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    parentNode: WorkflowElementId | Literal[""] | None = None
    errorStrategy: Literal["终止运行", "返回默认值", "进入异常分支"] | None = None
    timeout: Annotated[int, Field(ge=1)] | None = None
    retry: Annotated[int, Field(ge=0, le=10)] = 0
    defaultValue: str | None = None


class LegacyWorkflowNode(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    id: WorkflowElementId
    type: Literal["rect", "diamond"]
    x: float
    y: float
    text: WorkflowLabel | LegacyGraphText
    properties: LegacyNodeProperties

    def normalized(self) -> WorkflowNode:
        properties = self.properties
        config = properties.config.copy()
        fields: dict[str, JsonValue] = {}
        if properties.errorStrategy is not None:
            fields["failure_route"] = (
                "ERROR_EDGE" if properties.errorStrategy == "进入异常分支" else "STOP"
            )
        if properties.timeout is not None:
            fields["timeout_seconds"] = properties.timeout
        if properties.parentNode:
            fields["parent_id"] = properties.parentNode
        if properties.kind == "question-classifier" and "categories" not in config:
            names = config.get("分类")
            if isinstance(names, str):
                config["categories"] = [
                    name.strip() for name in names.replace("，", ",").split(",") if name.strip()
                ]
        if properties.kind == "loop" and config.get("最大次数") is not None:
            fields["max_iterations"] = config.get("最大次数")
        if properties.kind == "iteration" and config.get("并发数量") is not None:
            fields["concurrency"] = config.get("并发数量")
        return WorkflowNode.model_validate({
            "id": self.id, "kind": properties.kind,
            "title": self.text if isinstance(self.text, str) else self.text.value,
            "x": self.x, "y": self.y, "configuration": config, **fields,
        })


class LegacyWorkflowEdge(BaseModel):
    id: WorkflowElementId
    type: Literal["polyline"]
    sourceNodeId: WorkflowElementId
    targetNodeId: WorkflowElementId
    text: WorkflowLabel | LegacyGraphText | None = None

    def normalized(self) -> WorkflowEdge:
        label = self.text.value if isinstance(self.text, LegacyGraphText) else self.text
        return WorkflowEdge(
            id=self.id, source_id=self.sourceNodeId, target_id=self.targetNodeId,
            condition=label or "完成",
        )


class LegacyWorkflowGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nodes: Annotated[list[LegacyWorkflowNode], Field(min_length=1, max_length=500)]
    edges: Annotated[list[LegacyWorkflowEdge], Field(max_length=2000)]
    notes: list[Annotated[str, Field(min_length=1, max_length=2000, pattern=r"\S")]] = Field(
        default_factory=list[str],
    )


class LegacyWorkflowVariable(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    name: Annotated[
        str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*$", max_length=64),
    ]
    scope: Literal["输入变量", "环境变量", "会话变量", "系统变量"] | None = None
    type: WorkflowVariableType | None = None
    required: StrictBool = False
    description: Annotated[str, Field(max_length=1000)] = ""
    value: JsonValue = None
    credential_ref: WorkflowLabel | None = None

    @model_validator(mode="after")
    def require_credential_reference(self) -> Self:
        if self.type == "secret":
            if not self.credential_ref or "value" in self.model_fields_set:
                raise ValueError("旧版凭证变量需要引用且不能携带值")
        elif self.credential_ref is not None:
            raise ValueError("凭证引用只能用于凭证变量")
        return self

    def normalized(self, scope: WorkflowVariableScope) -> WorkflowVariable:
        value_type = self.type
        if value_type is None:
            python_type = type(self.value).__name__
            value_type = {
                "str": "string", "int": "integer", "float": "number", "bool": "boolean",
                "dict": "object", "list": "array",
            }.get(python_type, "string")
        fields: dict[str, JsonValue] = {}
        if value_type == "secret":
            fields["credential_ref"] = PACKAGE_CREDENTIAL_MARKER
        elif "value" in self.model_fields_set:
            fields["default_value"] = self.value
        return WorkflowVariable.model_validate({
            "name": self.name, "scope": scope, "type": value_type, "required": self.required,
            "purpose": self.description.strip() or self.name, **fields,
        })


class LegacyWorkflowDependency(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    type: LegacyDependencyKind
    id: WorkflowLabel
    version: WorkflowLabel
    status: WorkflowLabel | None = None


type LegacyVariables = Annotated[list[LegacyWorkflowVariable], Field(max_length=100)]


class LegacyWorkflowContent(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    graph: LegacyWorkflowGraph
    input_variables: LegacyVariables = Field(default_factory=list[LegacyWorkflowVariable])
    environment_variables: LegacyVariables = Field(default_factory=list[LegacyWorkflowVariable])
    conversation_variables: LegacyVariables = Field(default_factory=list[LegacyWorkflowVariable])
    system_variables: LegacyVariables = Field(default_factory=list[LegacyWorkflowVariable])
    dependencies: Annotated[list[LegacyWorkflowDependency], Field(max_length=500)] = Field(
        default_factory=list[LegacyWorkflowDependency],
    )
    triggers: Annotated[list[JsonValue], Field(max_length=100)] = Field(
        default_factory=list[JsonValue],
    )
    observability: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    features: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    settings: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    _chatflow_data: tuple[WorkflowMode, ChatflowFeatures] | None = PrivateAttr(default=None)
    _trigger_data: WorkflowTriggerDrafts | None = PrivateAttr(default=None)

    @property
    def chatflow_data(self) -> tuple[WorkflowMode, ChatflowFeatures] | None:
        return self._chatflow_data

    @property
    def trigger_data(self) -> WorkflowTriggerDrafts | None:
        return self._trigger_data

    @model_validator(mode="after")
    def normalize_triggers(self) -> Self:
        source = [LegacyTriggerDraft.model_validate(trigger) for trigger in self.triggers]
        if any(not trigger.consistent() for trigger in source):
            return self
        if "F08" in self.settings:
            snapshot = self.settings["F08"]
            if not isinstance(snapshot, dict) or set(snapshot) - {"fields", "time", "rows"}:
                return self
            if not any(
                item.fields.model_dump(by_alias=True) == snapshot.get("fields") for item in source
            ):
                return self
        credentials = {
            item.credential_ref: item.name for item in self.environment_variables
            if item.type == "secret" and item.credential_ref is not None
        }
        normalized: WorkflowTriggerDrafts = []
        for item in source:
            trigger = item.normalized(credentials)
            if trigger is None:
                return self
            normalized.append(trigger)
        if "triggers" in self.model_fields_set or normalized:
            self._trigger_data = normalized
        return self

    @model_validator(mode="after")
    def normalize_chatflow_features(self) -> Self:
        entry = self.settings.get("F12")
        raw = self.features
        if "F12" in self.settings:
            if not isinstance(entry, dict) or set(entry) - {"fields", "time", "rows"}:
                return self
            fields = entry.get("fields")
            if not isinstance(fields, dict) or entry.get("rows", []) != [] or (
                raw and fields != raw
            ):
                return self
            raw = fields
        if raw.keys() == {field.alias for field in LegacyChatflowFeatures.model_fields.values()}:
            features = LegacyChatflowFeatures.model_validate(raw)
            self._chatflow_data = (features.mode, features.normalized())
        return self

    @model_validator(mode="after")
    def validate_legacy_fields(self) -> Self:
        groups: tuple[tuple[list[LegacyWorkflowVariable], WorkflowVariableScope, str], ...] = (
            (self.input_variables, "INPUT", "输入变量"),
            (self.environment_variables, "ENVIRONMENT", "环境变量"),
            (self.conversation_variables, "SESSION", "会话变量"),
            (self.system_variables, "SYSTEM", "系统变量"),
        )
        for fields, scope, label in groups:
            for item in fields:
                if item.scope is not None and item.scope != label:
                    raise ValueError("旧版变量声明与所在分组不一致")
                if scope == "SYSTEM":
                    if item.name.removeprefix("sys.") not in WORKFLOW_SYSTEM_PURPOSES:
                        raise ValueError("旧版应用包包含未登记的系统变量")
                    if item.type not in (None, "string"):
                        raise ValueError("系统变量需要使用登记的类型")
                else:
                    item.normalized(scope)
        for node in self.graph.nodes:
            node.normalized()
        return self


class LegacyWorkflowApplication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: WorkflowLabel | None = None
    name: WorkflowLabel
    mode: WorkflowMode


class LegacyWorkflowPackage(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    kind: Literal["senly-workflow"]
    version: LegacyPackageVersion
    app: LegacyWorkflowApplication
    workflow: LegacyWorkflowContent

    @model_validator(mode="after")
    def require_v2_variable_metadata(self) -> Self:
        groups = (
            self.workflow.input_variables, self.workflow.environment_variables,
            self.workflow.conversation_variables, self.workflow.system_variables,
        )
        if self.version in (2, "2.0") and any(
            item.scope is None or item.type is None for group in groups for item in group
        ):
            raise ValueError("2.0 应用包需要明确声明变量作用域和类型")
        if self.app.name in {"__proto__", "prototype", "constructor"}:
            raise ValueError("应用名称使用了保留字段")
        return self

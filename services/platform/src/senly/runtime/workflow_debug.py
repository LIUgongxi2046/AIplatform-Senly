import json
import operator
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from functools import partial
from graphlib import TopologicalSorter
from typing import Annotated, Any, Literal, cast
from uuid import UUID

from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from senly.agent.workflow import WorkflowAgent, WorkflowPlanner
from senly.assets.errors import AssetFailure
from senly.assets.workflow import ERROR_LABELS, validate_workflow
from senly.contracts.workflow_models import (
    WORKFLOW_SYSTEM_NAMESPACE,
    ApplicationWorkflowView,
    WorkflowNode,
    WorkflowNodeKind,
    WorkflowVariable,
    workflow_system_variables,
)

from .workflow_assignment import ASSIGNMENT_KINDS, WorkflowAssignment

WORKFLOW_DEBUG_OUTPUT = "urn:senly:lld:runtime:1.0.0#/$defs/WorkflowDebugNodeOutput"
type Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
type DebugNodeState = Literal[
    "Succeeded", "Failed", "Running", "Pending", "Cancelled", "Skipped", "WaitingHuman", "Rejected",
    "Expired",
]
type DebugFailureStage = Literal["input", "node", "output"]
type Branch = Literal["IF", "ELSE"]
type RouteState = Literal["Selected", "Skipped", "Pending"]
VARIABLE = re.compile(r"\{\{\s*([\w:-]+(?:\.[\w-]+)*)\s*\}\}")
OUTPUT_NAME = re.compile(r"[\w-]+")
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,6})?")
HUMAN_KINDS = {"human-input", "human-input-v2"}
STRUCTURED_MODEL_KINDS = {"question-classifier", "parameter-extractor"}
MODEL_KINDS = {"llm", "agent", "agent-v2", *STRUCTURED_MODEL_KINDS}
PARAMETER_TYPES = {"array", "boolean", "integer", "number", "object", "string"}
VARIABLE_NAMESPACES = {
    "ENVIRONMENT": "env", "SESSION": "conversation", "SYSTEM": WORKFLOW_SYSTEM_NAMESPACE,
}
SUPPORTED_KINDS = {
    "start", "template-transform", "if-else", "list-operator", "variable-aggregator",
    "tool", "end", "answer",
    *MODEL_KINDS, *HUMAN_KINDS, *ASSIGNMENT_KINDS,
}
TERMINAL_KINDS = {"end", "answer"}
ORDERED_COMPARISONS = {
    **dict.fromkeys(("小于", "<"), operator.lt),
    **dict.fromkeys(("大于", ">"), operator.gt),
    **dict.fromkeys(("小于等于", "<="), operator.le),
    **dict.fromkeys(("大于等于", ">="), operator.ge),
}
TEXT_COMPARISONS = {
    **dict.fromkeys(("等于", "=", "=="), operator.eq),
    **dict.fromkeys(("不等于", "!="), operator.ne),
    "包含": operator.contains,
}
LIST_FILTER = re.compile(
    r"([\w-]+)\s*(<=|>=|==|!=|=|<|>|"
    r"(?<=\s)(?:小于等于|大于等于|不等于|等于|小于|大于|包含)(?=\s))\s*(\S.*)",
)


class WorkflowRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    edge_id: str
    source_id: str
    target_id: str
    label: str
    branch: str | None

    def state(
        self, source: Mapping[str, Any] | None, read_branch: Callable[[UUID, UUID], str],
    ) -> RouteState:
        if source is None or source["status"] not in {"Succeeded", "Skipped"}:
            return "Pending"
        if source["status"] == "Skipped":
            return "Skipped"
        if self.branch is None:
            return "Selected"
        step_id, ref = source["step_id"], source["result_ref"]
        if not isinstance(step_id, UUID) or not isinstance(ref, UUID):
            raise ValueError("已完成的分支节点缺少原结果引用")
        return "Selected" if read_branch(step_id, ref) == self.branch else "Skipped"


class WorkflowDebugEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edge_id: str
    source_id: str
    target_id: str
    label: str
    state: RouteState


class WorkflowDebugStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node_id: str
    title: str
    state: DebugNodeState
    result_ref: UUID | None
    elapsed_ms: Annotated[int, Field(ge=0)] | None
    node_kind: WorkflowNodeKind | None = None
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    wait_id: UUID | None = None
    decision_ref: UUID | None = None


class WorkflowDebugResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision_ref: UUID
    checksum: Digest
    output_schema_ref: UUID
    output_schema_checksum: Digest
    output: dict[str, Any] | None
    failed_at: DebugFailureStage | None
    steps: list[WorkflowDebugStep]
    edges: list[WorkflowDebugEdge] = Field(default_factory=list[WorkflowDebugEdge])


@dataclass(frozen=True)
class VariableRef:
    name: str
    node_id: str
    path: tuple[str, ...]

    def value(self, inputs: dict[str, dict[str, JsonValue]]) -> tuple[bool, JsonValue]:
        if self.node_id not in inputs:
            return False, None
        value: JsonValue = inputs[self.node_id]
        for part in self.path:
            if isinstance(value, dict) and part in value:
                value = value[part]
            elif (
                isinstance(value, list) and part.isascii() and part.isdecimal()
                and len(part) <= len(str(len(value)))
            ):
                index = int(part)
                if index >= len(value):
                    return False, None
                value = value[index]
            else:
                return False, None
        return True, value


@dataclass(frozen=True)
class Expression:
    segments: tuple[str | VariableRef, ...]

    @property
    def references(self) -> tuple[VariableRef, ...]:
        return tuple(part for part in self.segments if isinstance(part, VariableRef))

    def render(self, variables: dict[str, JsonValue]) -> JsonValue:
        if len(self.segments) == 1 and isinstance(first := self.segments[0], VariableRef):
            return variables[first.name]
        return "".join(
            segment if isinstance(segment, str) else _render_text(variables[segment.name])
            for segment in self.segments
        )

    @classmethod
    def compile(
        cls, raw: str, start_id: str, ancestors: set[str],
        declarations: dict[str, dict[str, bool]],
    ) -> "Expression":
        segments: list[str | VariableRef] = []
        previous = 0
        for match in VARIABLE.finditer(raw):
            if match.start() > previous:
                segments.append(raw[previous:match.start()])
            name = match[1]
            prefix, dot, fields = name.partition(".")
            source = start_id if not dot or prefix == "start" else prefix
            field = fields if dot else prefix
            names = declarations.get(source, {})
            declared = max((
                key for key in names if field == key or field.startswith(key + ".")
            ), key=len, default="")
            if source != start_id and source in declarations and not names.get(declared):
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_VARIABLE_UNAVAILABLE", "当前作用域没有可读取的变量",
                )
            if source not in ancestors and (source == start_id or source not in declarations):
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_REFERENCE_INVALID", "变量引用需要来自当前节点的上游路径",
                )
            suffix = field[len(declared):].removeprefix(".")
            path = (declared,) if declared else ()
            if suffix:
                path += tuple(suffix.split("."))
            segments.append(VariableRef(name, source, path))
            previous = match.end()
        if previous < len(raw):
            segments.append(raw[previous:])
        return cls(tuple(segments))


def _render_text(value: JsonValue) -> str:
    return value if isinstance(value, str) else json.dumps(
        value, ensure_ascii=False, separators=(",", ":"),
    )


def _number(value: JsonValue) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    raw = str(value).strip()
    return Decimal(raw) if NUMBER.fullmatch(raw) else None


@dataclass(frozen=True)
class WorkflowCondition:
    operation: str
    operand: JsonValue

    @classmethod
    def compile(cls, node: WorkflowNode) -> "WorkflowCondition":
        operation = node.configuration.get("运算符")
        if (
            not isinstance(operation, str)
            or operation.strip() not in (ORDERED_COMPARISONS.keys() | TEXT_COMPARISONS.keys())
            or "比较值" not in node.configuration
        ):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_CONDITION_INVALID", "条件节点需要运算符和比较值",
            )
        condition = cls(operation.strip(), node.configuration["比较值"])
        if condition.operation in ORDERED_COMPARISONS and _number(condition.operand) is None:
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_CONDITION_INVALID", "条件节点的比较值需要有效数字",
            )
        return condition

    def decide(self, value: JsonValue) -> Branch | None:
        ordered = ORDERED_COMPARISONS.get(self.operation)
        if ordered is not None:
            left, right = _number(value), _number(self.operand)
            if left is None or right is None:
                return None
            return "IF" if ordered(left, right) else "ELSE"
        comparison = TEXT_COMPARISONS[self.operation]
        matches = comparison(_render_text(value), _render_text(self.operand))
        return "IF" if matches else "ELSE"


@dataclass(frozen=True)
class WorkflowList:
    filter_field: str
    condition: WorkflowCondition | None
    sort_field: str
    descending: bool
    fields: tuple[str, ...]
    limit: int | None

    @classmethod
    def compile(cls, node: WorkflowNode) -> "WorkflowList":
        def setting(name: str) -> str:
            value = node.configuration.get(name, "")
            if not isinstance(value, str):
                raise AssetFailure(422, "DEBUG_WORKFLOW_LIST_INVALID", f"{name}需要使用文本配置")
            return value.strip()

        filter_text = setting("过滤条件")
        sort_field = setting("排序字段")
        direction = setting("排序方向")
        projection = setting("提取字段")
        limit = setting("取前数量")
        fields = tuple(field.strip() for field in projection.split(",")) if projection else ()
        if (
            any(not OUTPUT_NAME.fullmatch(field) for field in fields)
            or len(fields) != len(set(fields))
        ):
            raise AssetFailure(422, "DEBUG_WORKFLOW_LIST_INVALID", "提取字段需要使用不同的字段名称")
        if (
            (sort_field and not OUTPUT_NAME.fullmatch(sort_field))
            or direction not in {"", "升序", "降序"}
            or (direction and not sort_field)
        ):
            raise AssetFailure(422, "DEBUG_WORKFLOW_LIST_INVALID", "排序需要有效的字段和方向")
        if limit and not re.fullmatch(r"[0-9]{1,10}", limit):
            raise AssetFailure(422, "DEBUG_WORKFLOW_LIST_INVALID", "取前数量需要使用非负整数")
        match = LIST_FILTER.fullmatch(filter_text) if filter_text else None
        if filter_text and match is None:
            raise AssetFailure(422, "DEBUG_WORKFLOW_LIST_INVALID", "过滤需要字段、运算符和比较值")
        filter_field = ""
        condition = None
        if match is not None:
            filter_field, operation, operand = match.groups()
            condition = WorkflowCondition(operation, operand.strip())
            if operation in ORDERED_COMPARISONS and _number(condition.operand) is None:
                raise AssetFailure(422, "DEBUG_WORKFLOW_LIST_INVALID", "过滤的比较值需要有效数字")
        return cls(
            filter_field, condition, sort_field, direction == "降序", fields,
            int(limit) if limit else None,
        )

    def apply(self, source: JsonValue) -> list[JsonValue] | tuple[str, ...]:
        if not isinstance(source, list):
            return ("items",)
        selected: list[tuple[int, JsonValue]] = []
        for index, item in enumerate(source):
            if self.condition is not None:
                if not isinstance(item, dict) or self.filter_field not in item:
                    return ("items", str(index), self.filter_field)
                decision = self.condition.decide(item[self.filter_field])
                if decision is None:
                    return ("items", str(index), self.filter_field)
                if decision == "ELSE":
                    continue
            selected.append((index, item))
        if self.sort_field:
            sortable: list[tuple[str | Decimal, int, JsonValue]] = []
            for index, item in selected:
                if not isinstance(item, dict) or self.sort_field not in item:
                    return ("items", str(index), self.sort_field)
                raw = item[self.sort_field]
                key = raw if isinstance(raw, str) else _number(raw)
                if key is None or (sortable and type(key) is not type(sortable[0][0])):
                    return ("items", str(index), self.sort_field)
                sortable.append((key, index, item))
            sortable.sort(key=lambda item: item[0], reverse=self.descending)
            selected = [(index, item) for _, index, item in sortable]
        results: list[JsonValue] = []
        for index, item in selected[:self.limit]:
            if self.fields:
                for field in self.fields:
                    if not isinstance(item, dict) or field not in item:
                        return ("items", str(index), field)
                assert isinstance(item, dict)
                results.append({field: item[field] for field in self.fields})
            else:
                results.append(item)
        return results


@dataclass(frozen=True)
class WorkflowReview:
    principal_id: UUID
    hours: int

    @classmethod
    def compile(cls, node: WorkflowNode) -> "WorkflowReview":
        recipient = node.configuration.get("接收人")
        hours = node.configuration.get("等待小时")
        if (
            node.configuration.get("送达方式") != "Web 应用"
            or node.configuration.get("处理动作") != "批准:approve,退回:reject"
            or node.configuration.get("输入字段")
            or node.configuration.get("超时分支")
        ):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_REVIEW_UNSUPPORTED", "当前调试需要使用 Web 应用确认表单",
            )
        if not isinstance(recipient, str) or not re.fullmatch(
            r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", recipient,
        ):
            raise AssetFailure(422, "DEBUG_WORKFLOW_REVIEW_INVALID", "确认表单需要有效的员工编号")
        if not re.fullmatch(r"[1-9][0-9]{0,3}", str(hours)):
            raise AssetFailure(422, "DEBUG_WORKFLOW_REVIEW_INVALID", "确认表单需要有效的等待小时")
        return cls(UUID(recipient), int(str(hours)))


@dataclass(frozen=True)
class WorkflowAggregation:
    group: str
    output_type: str

    @classmethod
    def compile(cls, node: WorkflowNode) -> "WorkflowAggregation":
        group = node.configuration.get("变量分组")
        output_type = node.configuration.get("输出类型")
        if (
            not isinstance(group, str) or not 1 <= len(group.strip()) <= 200
            or not isinstance(output_type, str) or output_type not in PARAMETER_TYPES
        ):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_AGGREGATION_INVALID", "请配置聚合分组和输出类型",
            )
        return cls(group.strip(), output_type)

    def evaluate(
        self, references: dict[str, VariableRef], sources: dict[str, dict[str, JsonValue]],
        states: dict[str, str],
    ) -> tuple[dict[str, JsonValue], dict[str, JsonValue], list[tuple[str, str]]]:
        inputs: dict[str, JsonValue] = {}
        issues: list[tuple[str, str]] = []
        records: list[JsonValue] = []
        for name, ref in references.items():
            state = states.get(ref.node_id)
            if state == "Skipped":
                records.append({"reference": name, "state": "Skipped"})
                continue
            if state == "Failed":
                records.append({"reference": name, "state": "Failed"})
                issues.append((name, "aggregation_source_failed"))
                continue
            present, value = ref.value(sources)
            if state != "Succeeded" or not present:
                records.append({"reference": name, "state": "Missing"})
                issues.append((name, "aggregation_source_missing"))
                continue
            records.append({"reference": name, "state": "Succeeded"})
            inputs[name] = value
        output: dict[str, JsonValue] = {"group": self.group, "sources": records}
        if not inputs and not issues:
            issues.append(("output", "aggregation_empty"))
        if issues:
            return inputs, output, issues

        if self.output_type == "array":
            output["output"] = list(inputs.values())
        elif self.output_type == "object":
            merged: dict[str, JsonValue] = {}
            for name, value in inputs.items():
                if not isinstance(value, dict):
                    issues.append((name, "type"))
                elif not merged.keys().isdisjoint(value):
                    issues.append((name, "aggregation_conflict"))
                else:
                    merged.update(value)
            if not issues:
                output["output"] = merged
        elif len(inputs) != 1:
            issues.append(("output", "aggregation_conflict"))
        else:
            ((name, value),) = inputs.items()
            validator = cast(Validator, Draft202012Validator({"type": self.output_type}))
            if validator.is_valid(value):
                output["output"] = value
            else:
                issues.append((name, "type"))
        return inputs, output, issues


@dataclass(frozen=True)
class WorkflowToolNode:
    tool_id: str
    static_arguments: dict[str, JsonValue]
    expression_arguments: dict[str, str]

    @classmethod
    def compile(cls, node: WorkflowNode) -> "WorkflowToolNode":
        tool_id = node.configuration.get("工具")
        if not isinstance(tool_id, str) or not tool_id.strip():
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_TOOL_INVALID", "工具节点需要配置有效的工具编号",
            )
        raw_args = node.configuration.get("参数")
        parsed: dict[str, Any]
        if raw_args in (None, ""):
            parsed = {}
        elif isinstance(raw_args, dict):
            parsed = dict(raw_args)
        elif isinstance(raw_args, str):
            try:
                loaded = json.loads(raw_args)
            except json.JSONDecodeError as error:
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_TOOL_INVALID", "工具节点参数需要有效的 JSON 对象",
                ) from error
            if not isinstance(loaded, dict):
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_TOOL_INVALID", "工具节点参数需要 JSON 对象",
                )
            parsed = dict(loaded)
        else:
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_TOOL_INVALID", "工具节点参数需要 JSON 对象",
            )
        static_args: dict[str, JsonValue] = {}
        expr_args: dict[str, str] = {}
        for key, value in parsed.items():
            if not isinstance(key, str) or not key.strip():
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_TOOL_INVALID", "工具节点参数名必须为非空字符串",
                )
            if isinstance(value, str):
                expr_args[key] = value
            else:
                static_args[key] = cast(JsonValue, value)
        return cls(tool_id.strip(), static_args, expr_args)


@dataclass(frozen=True)
class WorkflowDebugNode:
    node: WorkflowNode
    dependencies: tuple[str, ...]
    expressions: dict[str, Expression]
    condition: WorkflowCondition | None = None
    review: WorkflowReview | None = None
    list_operation: WorkflowList | None = None
    model_output_schema: dict[str, Any] | bool | None = None
    agent: WorkflowAgent | None = None
    planner: WorkflowPlanner | None = None
    aggregation: WorkflowAggregation | None = None
    assignment: WorkflowAssignment | None = None
    tool_node: WorkflowToolNode | None = None

    @property
    def references(self) -> dict[str, VariableRef]:
        return {item.name: item for expr in self.expressions.values() for item in expr.references}

    def evaluate(
        self, sources: dict[str, dict[str, JsonValue]],
    ) -> tuple[dict[str, JsonValue], dict[str, JsonValue] | None, list[str]]:
        inputs: dict[str, JsonValue] = {}
        missing: list[str] = []
        for name, ref in self.references.items():
            present, value = ref.value(sources)
            if present:
                inputs[name] = value
            else:
                missing.append(name)
        if missing:
            return inputs, None, missing
        if self.assignment is not None and not self.expressions:
            return inputs, {"value": self.assignment.configured_value}, []
        return inputs, {name: expr.render(inputs) for name, expr in self.expressions.items()}, []


def _expressions(
    node: WorkflowNode, start: str, ancestors: set[str], agent: WorkflowAgent | None,
    declarations: dict[str, dict[str, bool]], assignment: WorkflowAssignment | None,
    tool_node: WorkflowToolNode | None = None,
) -> dict[str, Expression]:
    compile_expression = partial(
        Expression.compile, start_id=start, ancestors=ancestors, declarations=declarations,
    )
    if node.kind == "start":
        return {}
    if tool_node is not None:
        return {
            key: compile_expression(template)
            for key, template in tool_node.expression_arguments.items()
        }
    if assignment is not None:
        value = assignment.configured_value
        return {"value": compile_expression(value)} if isinstance(value, str) else {}
    if node.kind == "if-else":
        value = node.configuration.get("变量")
        if not isinstance(value, str) or not VARIABLE.fullmatch(value.strip()):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_CONDITION_INVALID", "条件变量需要有效的上游引用",
            )
        return {"value": compile_expression(value.strip())}
    if node.kind == "list-operator":
        value = node.configuration.get("输入")
        if not isinstance(value, str) or not VARIABLE.fullmatch(value.strip()):
            raise AssetFailure(422, "DEBUG_WORKFLOW_LIST_INVALID", "列表输入需要有效的上游引用")
        return {"items": compile_expression(value.strip())}
    if node.kind == "variable-aggregator":
        raw = node.configuration.get("输入")
        values = [item.strip() for item in re.split("[,，]", raw)] if isinstance(raw, str) else []
        if not 1 <= len(values) <= 100 or any(not VARIABLE.fullmatch(item) for item in values):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_AGGREGATION_INVALID", "聚合输入需要上游变量引用",
            )
        expressions: dict[str, Expression] = {}
        paths: set[tuple[str, tuple[str, ...]]] = set()
        for value in values:
            expression = compile_expression(value)
            (ref,) = expression.references
            path = (ref.node_id, ref.path)
            if path in paths:
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_AGGREGATION_INVALID", "聚合输入引用需要唯一",
                )
            paths.add(path)
            expressions[ref.name] = expression
        return expressions
    if node.kind == "llm":
        system, user = node.configuration.get("System", ""), node.configuration.get("User")
        if not isinstance(system, str) or not isinstance(user, str) or not user.strip():
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_MODEL_INPUT_INVALID", "模型节点需要有效的 System 与 User 配置",
            )
        return {
            "system": compile_expression(system), "user": compile_expression(user),
        }
    if node.kind in STRUCTURED_MODEL_KINDS:
        user = node.configuration.get("输入")
        system = node.configuration.get("指令", "")
        if not isinstance(user, str) or not user.strip() or not isinstance(system, str):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_MODEL_INPUT_INVALID", "请配置有效的输入和指令",
            )
        if node.kind == "question-classifier":
            system = "按输出 Schema 选择一个已登记分类。\n" + system
        else:
            system = "按输出 Schema 提取已声明的字段。缺少依据时保留缺失字段，禁止编造取值。"
        return {
            "system": compile_expression(system), "user": compile_expression(user),
        }
    if agent is not None:
        return {"instruction": compile_expression(agent.instruction)}
    if node.kind == "agent-v2":
        return {"task": Expression((VariableRef("start", start, ()),))}
    if node.kind in HUMAN_KINDS:
        prompt = node.configuration.get("表单")
        if not isinstance(prompt, str) or not prompt.strip():
            raise AssetFailure(422, "DEBUG_WORKFLOW_REVIEW_INVALID", "确认表单需要有效的提示内容")
        return {"prompt": compile_expression(prompt)}
    if node.kind in {"template-transform", "answer"}:
        field = "模板" if node.kind == "template-transform" else "回复模板"
        template = node.configuration.get(field, "")
        if not isinstance(template, str):
            raise AssetFailure(422, "DEBUG_WORKFLOW_OUTPUT_INVALID", "模板需要使用文本配置")
        return {"text": compile_expression(template)}

    raw = node.configuration.get("输出变量", "")
    if not isinstance(raw, str):
        raise AssetFailure(422, "DEBUG_WORKFLOW_OUTPUT_INVALID", "请检查流程输出变量的配置")
    result: dict[str, Expression] = {}
    for binding in raw.split(",") if raw.strip() else []:
        field, equals, template = binding.partition("=")
        name = field.strip()
        if not equals or not OUTPUT_NAME.fullmatch(name) or name in result or len(result) == 100:
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_OUTPUT_INVALID", "输出变量需要唯一名称以及等号连接的表达式",
            )
        result[name] = compile_expression(template.strip())
    return result


def _model_output_schema(node: WorkflowNode) -> dict[str, Any] | bool | None:
    if node.kind == "question-classifier":
        categories = cast(list[str], node.configuration["categories"])
        return {
            "type": "object", "properties": {"category": {"type": "string", "enum": categories}},
            "required": ["category"], "additionalProperties": False,
        }
    if node.kind == "parameter-extractor":
        raw = node.configuration.get("参数")
        if not isinstance(raw, str) or node.configuration.get("提取模式") != "Function Calling":
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_PARAMETER_INVALID", "请配置参数及 Function Calling 提取模式",
            )
        properties: dict[str, dict[str, str]] = {}
        for entry in re.split("[,，]", raw):
            field, separator, kind = entry.partition(":")
            name, kind = field.strip(), kind.strip()
            if (
                not separator or not OUTPUT_NAME.fullmatch(name) or name in properties
                or kind not in PARAMETER_TYPES or len(properties) == 100
            ):
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_PARAMETER_INVALID", "参数需要唯一名称和支持的类型",
                )
            properties[name] = {"type": kind}
        return {"type": "object", "properties": properties,
                "required": list(properties), "additionalProperties": False}
    if node.kind != "llm" or node.configuration.get("输出格式") != "JSON Schema":
        return None
    raw = node.configuration.get("结构")
    schema: JsonValue = json.loads(raw) if isinstance(raw, str) else raw
    validator = cast(Validator, Draft202012Validator(Draft202012Validator.META_SCHEMA))
    if not isinstance(schema, (dict, bool)) or not validator.is_valid(schema):
        raise AssetFailure(
            422, "DEBUG_WORKFLOW_MODEL_OUTPUT_SCHEMA_INVALID", "模型结构需要有效的 JSON Schema",
        )
    return schema


@dataclass(frozen=True)
class WorkflowDebugPlan:
    source: ApplicationWorkflowView
    revision_ref: UUID
    checksum: str
    start_id: str
    terminal_id: str
    nodes: dict[str, WorkflowDebugNode]
    shared_content_ref: UUID | None
    routes: tuple[WorkflowRoute, ...]
    review_node_id: str | None
    variables: tuple[WorkflowVariable, ...]
    namespace_names: frozenset[str]

    def prepare_input(
        self, supplied: dict[str, JsonValue],
    ) -> tuple[dict[str, JsonValue], list[tuple[str, str]]]:
        values = dict(supplied)
        issues: list[tuple[str, str]] = []
        for variable in self.variables:
            if variable.scope != "INPUT":
                continue
            name = variable.name
            if name not in values and "default_value" in variable.model_fields_set:
                values[name] = variable.default_value
            if name in values and not variable.accepts(values[name]):
                issues.append((name, "type"))
            elif name not in values and variable.required:
                issues.append((name, "required"))
        return values, issues

    def scoped_values(
        self, system: dict[str, JsonValue], session: Mapping[str, JsonValue] | None = None,
    ) -> dict[str, dict[str, JsonValue]]:
        values: dict[str, dict[str, JsonValue]] = {name: {} for name in self.namespace_names}
        for variable in self.variables:
            namespace = VARIABLE_NAMESPACES.get(variable.scope)
            if namespace is None or namespace not in values or variable.type == "secret":
                continue
            if variable.scope == "SYSTEM":
                values[namespace][variable.name] = system[variable.name]
            elif variable.scope == "SESSION" and session is not None and variable.name in session:
                stored = session[variable.name]
                if not variable.accepts(stored):
                    raise AssetFailure(
                        422, "DEBUG_WORKFLOW_SESSION_VARIABLE_INVALID",
                        "会话变量不符合当前声明类型",
                    )
                values[namespace][variable.name] = stored
            elif "default_value" in variable.model_fields_set:
                values[namespace][variable.name] = variable.default_value
        return values

    @property
    def model_node_ids(self) -> tuple[str, ...]:
        return tuple(key for key, step in self.nodes.items() if step.node.kind in MODEL_KINDS)

    @property
    def tool_node_ids(self) -> tuple[str, ...]:
        return tuple(key for key, step in self.nodes.items() if step.tool_node is not None)

    @classmethod
    def compile(
        cls, source: ApplicationWorkflowView, shared_content_ref: UUID | None,
    ) -> "WorkflowDebugPlan":
        graph = source.workflow
        if graph is None or source.workflow_revision_ref is None or source.checksum is None:
            raise AssetFailure(422, "DEBUG_WORKFLOW_REQUIRED", "运行前需要保存当前工作流")
        validate_workflow(graph.model_dump(mode="json", exclude_unset=True), complete=True)
        terminals = [node.id for node in graph.nodes if node.kind in TERMINAL_KINDS]
        review_nodes = [node.id for node in graph.nodes if node.kind in HUMAN_KINDS]
        if (
            len(terminals) != 1
            or len(review_nodes) > 1
            or any(node.kind not in SUPPORTED_KINDS for node in graph.nodes)
            or any(edge.condition.casefold().strip() in ERROR_LABELS for edge in graph.edges)
            or any(edge.source_id in terminals for edge in graph.edges)
        ):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_UNSUPPORTED", "该工作流中的节点或分支尚未接入调试执行服务",
            )
        start = next(node.id for node in graph.nodes if node.kind == "start")
        by_id = {node.id: node for node in graph.nodes}
        declarations: dict[str, dict[str, bool]] = {}
        for variable in graph.variables:
            namespace = VARIABLE_NAMESPACES.get(variable.scope)
            if namespace is not None:
                declarations.setdefault(namespace, {})[variable.name] = variable.type != "secret"
        system = workflow_system_variables(graph)
        if system:
            declarations[WORKFLOW_SYSTEM_NAMESPACE] = {item.name: True for item in system}
        if not declarations.keys().isdisjoint(by_id):
            raise AssetFailure(422, "DEBUG_WORKFLOW_REFERENCE_INVALID", "节点编号与变量作用域冲突")
        if "start" in by_id and start != "start":
            raise AssetFailure(422, "DEBUG_WORKFLOW_REFERENCE_INVALID", "开始节点引用有歧义")
        namespaces = frozenset(declarations)
        declarations[start] = {item.name: True for item in graph.variables if item.scope == "INPUT"}
        session_variables = {item.name: item for item in graph.variables if item.scope == "SESSION"}
        dependencies: dict[str, dict[str, None]] = {node.id: {} for node in graph.nodes}
        routes: list[WorkflowRoute] = []
        for edge in graph.edges:
            dependencies[edge.target_id][edge.source_id] = None
            branch = None
            if by_id[edge.source_id].kind == "if-else":
                branch = "IF" if edge.condition.casefold().strip() == "if" else "ELSE"
            elif by_id[edge.source_id].kind == "question-classifier":
                branch = edge.condition.strip()
            routes.append(WorkflowRoute(
                edge_id=edge.id, source_id=edge.source_id, target_id=edge.target_id,
                branch=branch, label=edge.condition,
            ))
        ancestors: dict[str, set[str]] = {}
        nodes: dict[str, WorkflowDebugNode] = {}
        for node_id in TopologicalSorter(dependencies).static_order():
            direct = tuple(dependencies[node_id])
            upstream = set(direct).union(*(ancestors[key] for key in direct))
            ancestors[node_id] = upstream
            node = by_id[node_id]
            condition = WorkflowCondition.compile(node) if node.kind == "if-else" else None
            review = WorkflowReview.compile(node) if node.kind in HUMAN_KINDS else None
            list_operation = WorkflowList.compile(node) if node.kind == "list-operator" else None
            agent = WorkflowAgent.compile(node.configuration) if node.kind == "agent" else None
            planner = (
                WorkflowPlanner.compile(node.configuration) if node.kind == "agent-v2" else None
            )
            aggregation = (
                WorkflowAggregation.compile(node) if node.kind == "variable-aggregator" else None
            )
            assignment = (
                WorkflowAssignment.compile(node, session_variables)
                if node.kind in ASSIGNMENT_KINDS else None
            )
            tool_node = WorkflowToolNode.compile(node) if node.kind == "tool" else None
            nodes[node_id] = WorkflowDebugNode(
                node, direct,
                _expressions(node, start, upstream, agent, declarations, assignment, tool_node),
                condition, review, list_operation, _model_output_schema(node), agent, planner,
                aggregation, assignment, tool_node,
            )
        if not any(
            ref.node_id == WORKFLOW_SYSTEM_NAMESPACE
            for node in nodes.values() for ref in node.references.values()
        ):
            namespaces -= {WORKFLOW_SYSTEM_NAMESPACE}
        variables = tuple(item for item in graph.variables if item.scope != "SYSTEM")
        return cls(
            source, source.workflow_revision_ref, source.checksum, start, terminals[0], nodes,
            shared_content_ref, tuple(routes), review_nodes[0] if review_nodes else None,
            variables + tuple(system), namespaces,
        )

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import JsonValue, TypeAdapter

from senly.assets.errors import AssetFailure
from senly.contracts.workflow_models import WorkflowNode, WorkflowVariable

ASSIGNMENT_KINDS = {"variable-assigner", "assigner"}
SESSION_VARIABLE_PREFIX = "conversation."
JSON_VALUE: TypeAdapter[JsonValue] = TypeAdapter(JsonValue)


@dataclass(frozen=True)
class WorkflowAssignment:
    variable: WorkflowVariable
    mode: Literal["覆盖", "追加"]
    configured_value: JsonValue

    @classmethod
    def compile(
        cls, node: WorkflowNode, session_variables: Mapping[str, WorkflowVariable],
    ) -> "WorkflowAssignment":
        target = node.configuration.get("目标变量")
        mode = node.configuration.get("赋值方式")
        if (
            not isinstance(target, str) or not target.startswith(SESSION_VARIABLE_PREFIX)
            or (mode != "覆盖" and mode != "追加") or "值" not in node.configuration
        ):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_ASSIGNMENT_INVALID", "请配置会话变量、赋值方式和赋值内容",
            )
        variable = session_variables.get(target.removeprefix(SESSION_VARIABLE_PREFIX))
        if variable is None or (mode == "追加" and variable.type not in {"array", "array[string]"}):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_ASSIGNMENT_INVALID", "变量未声明或类型不支持此赋值方式",
            )
        return cls(variable, mode, JSON_VALUE.validate_python(node.configuration["值"]))

    def apply(self, previous: JsonValue, value: JsonValue) -> tuple[bool, JsonValue]:
        if self.mode == "追加":
            if previous is not None and not isinstance(previous, list):
                return False, None
            value = [*(previous if isinstance(previous, list) else []), value]
        if not self.variable.accepts(value):
            return False, None
        return True, value

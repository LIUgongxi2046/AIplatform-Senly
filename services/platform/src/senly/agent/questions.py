from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Annotated, Self
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.agent.tool_registry import AgentToolPublication, ToolRegistry
from senly.contracts.catalog import ToolDefinition
from senly.contracts.core_models import Kind1, WaitDecision1, WaitDecision2
from senly.contracts.runtime_models import (
    Kind,
    Question,
    QuestionType,
    RunWaitStatus,
    SchemaVersionBinding,
    WaitResult,
)
from senly.contracts.tool_models import AskUserQuestionInput, AskUserQuestionResult
from senly.identity.models import TrustedExecutionContext
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import RunService


class QuestionBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    object_id: UUID
    object_version: Annotated[str, Field(min_length=1)]
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    question_type: QuestionType
    responsible_principal_id: UUID
    responsible_role: Annotated[str | None, Field(min_length=1, max_length=128)]
    wake_condition_ref: Annotated[str, Field(min_length=1)]
    answer_schema: SchemaVersionBinding | None

    @model_validator(mode="after")
    def check_answer(self) -> Self:
        if (self.question_type is QuestionType.CONFIRM_ACTION) != (self.answer_schema is None):
            raise ValueError("确认问题与信息问题需要对应的回答方式")
        return self


@dataclass(frozen=True)
class AgentDecision:
    decision_ref: UUID
    object_version: str
    parameter_hash: str
    decision: WaitDecision1 | WaitDecision2


def _question_wait_id(step_id: UUID, object_id: UUID, version: str, parameter_hash: str) -> UUID:
    return uuid5(step_id, f"ask_user_question/{object_id}/{version}/{parameter_hash}")


class AgentQuestions:
    def __init__(
        self,
        runs: RunService,
        registry: ToolRegistry,
        authorize: Callable[[Connection, TrustedExecutionContext, UUID, str], None],
    ) -> None:
        self.runs = runs
        self.registry = registry
        self.authorize = authorize

    @staticmethod
    def _scope(context: TrustedExecutionContext, lease: JobLease) -> RunScope:
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        if (scope.environment_id, scope.organization_id) != (
            context.environment_id, context.organization_id,
        ):
            raise PermissionError("工具调用超出原运行范围")
        return scope

    def _question_tool(
        self,
        connection: Connection,
        scope: RunScope,
        context: TrustedExecutionContext,
        step_id: UUID,
        object_id: UUID,
    ) -> ToolDefinition:
        set_scope(connection, scope)
        self.authorize(connection, context, object_id, "wait.create")
        run = self.runs.stream.locked_run(connection, scope)
        if (run["initiator_id"], run["purpose"]) != (context.initiator_id, context.purpose):
            raise PermissionError("工具调用与原发起人或用途不一致")
        node_key = connection.execute(
            text(
                "SELECT node_key FROM runtime.step WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id"
            ),
            {**scope.parameters(), "step_id": step_id},
        ).scalar_one()
        node = next(node for node in run["admission"]["nodes"] if node["node_key"] == node_key)
        if "agent_tools" not in node:
            raise PermissionError("当前步骤没有发布 Agent 工具")
        publication = AgentToolPublication.model_validate(node["agent_tools"])
        tool = self.registry.resolve(publication, "ask_user_question")
        if (tool.operation_id, tool.permission) != ("persistWait", "wait.create"):
            raise PermissionError("已发布的提问工具缺少匹配的后端权限")
        return tool

    def ask(
        self,
        context: TrustedExecutionContext,
        lease: JobLease,
        binding: QuestionBinding,
        payload: JsonValue,
        *,
        connection: Connection | None = None,
    ) -> AskUserQuestionResult:
        if connection is not None and not connection.in_transaction():
            raise ValueError("登记人工问题需要调用方当前事务")
        scope = self._scope(context, lease)
        wait_id = _question_wait_id(
            lease.step_id, binding.object_id, binding.object_version, binding.parameter_hash,
        )
        transaction = self.runs.engine.begin() if connection is None else nullcontext(connection)
        with transaction as connection:
            tool = self._question_tool(connection, scope, context, lease.step_id, binding.object_id)
            self.registry.validate_input(tool, payload)
            proposed = AskUserQuestionInput.model_validate(payload)
            if (
                proposed.object_ref != binding.object_id
                or proposed.parameter_hash != binding.parameter_hash
                or proposed.question_type.value != binding.question_type.value
            ):
                raise PermissionError("人工问题与原对象、参数或问题类型不一致")
            question = Question(
                question_type=binding.question_type, prompt_text=proposed.prompt_text,
                object_ref=binding.object_id, parameter_hash=binding.parameter_hash,
                expires_at=proposed.expires_at,
            )
            wait = WaitResult(
                schema_version="1.0.0", environment_id=scope.environment_id,
                organization_id=scope.organization_id, run_id=scope.run_id, step_id=lease.step_id,
                wait_id=wait_id, version="1", kind=Kind.HUMAN, status=RunWaitStatus.Pending,
                object_id=binding.object_id, object_version=binding.object_version,
                parameter_hash=binding.parameter_hash,
                responsible_principal_id=binding.responsible_principal_id,
                responsible_role=binding.responsible_role, expires_at=question.expires_at,
                wake_condition_ref=binding.wake_condition_ref, question=question,
                answer_schema=binding.answer_schema, source_ref=None, decision_ref=None,
                resolution_ref=None, evidence_refs=[],
            )
            if wait.answer_schema is not None:
                self.runs.results.registry.require_schema_references(
                    [str(wait.answer_schema.schema_id)],
                )
            result = AskUserQuestionResult(wait_id=wait_id)
            self.registry.validate_result(tool, result.model_dump(mode="json"))
            original = connection.execute(
                text(
                    "SELECT document FROM runtime.wait WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id "
                    "AND wait_id=:wait_id"
                ),
                {**scope.parameters(), "step_id": lease.step_id, "wait_id": wait_id},
            ).scalar_one_or_none()
            if original is not None:
                saved = WaitResult.model_validate(original)
                mutable_fields = {
                    "version", "status", "decision_ref", "resolution_ref", "evidence_refs",
                }
                if saved.model_dump(exclude=mutable_fields) != wait.model_dump(
                    exclude=mutable_fields,
                ):
                    raise ValueError("请求内容与原等待不一致")
                return result
            self.runs.persist_waits_in_transaction(connection, lease, (wait,), lease.run_version)
            return result

    def read_decision(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        lease: JobLease,
        wait_id: UUID,
    ) -> AgentDecision:
        if not connection.in_transaction():
            raise ValueError("读取原决定需要调用方当前事务")
        scope = self._scope(context, lease)
        self._question_tool(connection, scope, context, lease.step_id, context.resource_id)
        self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
        row = connection.execute(
            text(
                "SELECT status,version,document,decision_ref,decision_document "
                "FROM runtime.wait WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id "
                "AND wait_id=:wait_id"
            ),
            {**scope.parameters(), "step_id": lease.step_id, "wait_id": wait_id},
        ).one_or_none()
        if row is None:
            raise LookupError("当前步骤没有对应原等待")
        wait = WaitResult.model_validate(row.document)
        if (
            (wait.environment_id, wait.organization_id, wait.run_id, wait.step_id)
            != (scope.environment_id, scope.organization_id, scope.run_id, lease.step_id)
            or wait.kind is not Kind.HUMAN
            or wait.object_id != context.resource_id
            or wait.wait_id != wait_id
            or _question_wait_id(
                lease.step_id, wait.object_id, wait.object_version, wait.parameter_hash,
            ) != wait_id
        ):
            raise PermissionError("原等待与已获准的提问对象不一致")
        if (
            wait.status is not RunWaitStatus.Resolved or row.status != wait.status.value
            or wait.version != str(row.version) or row.version < 2
            or wait.question is None or wait.decision_ref is None
            or wait.decision_ref != row.decision_ref or wait.resolution_ref != str(row.decision_ref)
            or wait.question.object_ref != wait.object_id
            or wait.question.parameter_hash != wait.parameter_hash
            or row.decision_document is None
        ):
            raise ValueError("原等待缺少有效人工决定")
        stored = row.decision_document
        decider = TrustedExecutionContext.model_validate(stored["context"])
        if (
            decider.environment_id != scope.environment_id
            or decider.organization_id != scope.organization_id
            or decider.purpose != context.purpose
            or decider.executor_id != wait.responsible_principal_id
            or decider.action != "wait.decide" or decider.resource_id != wait_id
        ):
            raise PermissionError("人工决定与原责任人及授权范围不一致")
        answer_schema_ref = None
        if wait.answer_schema is not None:
            answer_schema_ref = str(wait.answer_schema.schema_id)
            if (
                self.runs.results.schema_versions.get(answer_schema_ref)
                != wait.answer_schema.schema_version
            ):
                raise ValueError("原回答Schema版本当前不可用")
        decision = self.runs.results.registry.decode_wait_decision(
            stored["decision"], question_type=wait.question.question_type.value,
            parameter_hash=wait.parameter_hash, expected_version=str(row.version - 1),
            answer_schema_ref=answer_schema_ref,
        ).decision
        if isinstance(decision, WaitDecision1) and decision.kind is not Kind1.APPROVE:
            raise PermissionError("原确认决定未授权继续执行")
        return AgentDecision(wait.decision_ref, wait.object_version, wait.parameter_hash, decision)

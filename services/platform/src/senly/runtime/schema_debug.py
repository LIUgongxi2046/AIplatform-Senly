import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import cache, partial
from itertools import islice
from time import monotonic_ns
from typing import Annotated, Any, Literal, cast
from uuid import UUID, uuid4, uuid5

from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue
from referencing import Registry
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, RowMapping

from senly.agent.skill_bindings import SkillBinding
from senly.agent.skills import SkillResolver
from senly.agent.tool_registry import AgentToolPublication
from senly.agent.workflow import (
    AGENT_DECISION_SCHEMA,
    AGENT_PLAN_SCHEMA,
    WorkflowAgent,
    WorkflowAgentAnswer,
    WorkflowAgentToolCall,
    WorkflowPlanner,
    WorkflowPlanProposal,
    WorkflowPlanStep,
    agent_decision,
    agent_decision_validator,
    agent_plan_validator,
)
from senly.assets.errors import AssetFailure
from senly.contracts.asset_models import ContextProfileDefinition
from senly.contracts.capability_models import ModelStatus
from senly.contracts.catalog import ToolDefinition
from senly.contracts.catalog_models import (
    ApplicationInferencePolicy,
    ApplicationSchemaDocument,
    ApplicationView,
    AssetContentView,
)
from senly.contracts.core_models import SessionScope
from senly.contracts.metering_models import ModelCallSendState, ModelCallView
from senly.contracts.models import (
    CreateRunRequest,
    ErrorEnvelope,
    RecoveryAction,
    RunInput1,
    RunView,
)
from senly.contracts.runtime_models import Kind, Question, QuestionType, RunWaitStatus, WaitResult
from senly.contracts.signing import parameter_digest
from senly.contracts.workflow_models import ApplicationWorkflowView
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.service import IdentityService
from senly.metering.models import HistoricalAttribution
from senly.model_gateway.bindings import ModelSelection
from senly.model_gateway.cp01 import (
    AgentModelOutput,
    ModelGateway,
    WorkflowGatewayRequest,
    workflow_invocation_key,
)
from senly.model_gateway.errors import ModelUnavailable
from senly.model_gateway.tokenizer import TextCapacityLimits

from .admission import (
    PUBLISHED_WORKFLOW_QUEUE,
    SCHEMA_DEBUG_NODE,
    SCHEMA_DEBUG_QUEUE,
    SCHEMA_DEBUG_REPORT,
    SCHEMA_DEBUG_REVIEW_QUEUE,
    SCHEMA_DEBUG_VARIABLES,
)
from .cursors import CursorCodec
from .errors import DebugContinuationEvidenceUnavailable, DebugContinuationReceiptRequired
from .lifecycle import TERMINAL_STATES
from .queue import JobLease, RuntimeQueue
from .results import RunScope, set_scope
from .service import RunService
from .trigger_events import (
    TriggerPublication,
    TriggerRunEvent,
    authenticated_trigger_event,
    trigger_workflow_variables,
)
from .workflow_authority import check_workflow_authority
from .workflow_debug import (
    MODEL_KINDS,
    STRUCTURED_MODEL_KINDS,
    VARIABLE,
    WORKFLOW_DEBUG_OUTPUT,
    WorkflowDebugEdge,
    WorkflowDebugNode,
    WorkflowDebugPlan,
    WorkflowDebugResult,
    WorkflowDebugStep,
    WorkflowReview,
)
from .workflow_session import WorkflowSession
from .workflow_tools import WorkflowTools

type DebugScenario = Literal["standard", "missing_required"]
type Version = Annotated[str, Field(pattern="^[1-9][0-9]{0,18}$")]
type Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
type BindModelIdentity = Callable[[AuthenticatedIdentity], AbstractContextManager[None]]


class SchemaDebugInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_revision: Version
    input: Annotated[dict[str, Any], Field(max_length=100)]
    deadline_at: AwareDatetime
    session_id: UUID | None = None
    scenario: DebugScenario
    scope: Literal["schema", "workflow"] = "schema"


class SchemaDebugIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: list[str]
    keyword: str


def application_schema_issues(
    asset: AssetContentView, variables: dict[str, Any],
) -> list[SchemaDebugIssue]:
    schema = ApplicationSchemaDocument.model_validate(asset.content).schema_
    validator = cast(Validator, Draft202012Validator(
        schema, registry=Registry(), format_checker=Draft202012Validator.FORMAT_CHECKER,
    ))
    return [
        SchemaDebugIssue(
            path=[str(part) for part in error.absolute_path], keyword=str(error.validator),
        )
        for error in islice(validator.iter_errors(variables), 51)
    ]


class SchemaDebugReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_revision: Version
    input_schema_ref: UUID
    input_schema_checksum: Digest
    configuration_checksum: Digest
    scenario: DebugScenario
    passed: bool
    issues: list[SchemaDebugIssue]
    truncated: bool
    workflow: WorkflowDebugResult | None = None


class SchemaDebugView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    session_id: UUID
    initiator_id: UUID
    execution_state: Literal[
        "Succeeded", "Failed", "Running", "WaitingHuman", "Rejected", "Cancelled", "Expired",
    ]
    created_at: AwareDatetime
    report: SchemaDebugReport


class SchemaDebugHistory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[SchemaDebugView]
    next_cursor: str | None = None


class WorkflowSampleSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    content_ref: UUID
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class WorkflowResumeProof(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    graph: ApplicationWorkflowView
    input_asset: AssetContentView
    output_asset: AssetContentView
    authorities: tuple[TrustedExecutionContext, ...]
    sample_source: WorkflowSampleSource | None = None
    agent_tools: dict[str, AgentToolPublication] = Field(default_factory=dict)
    agent_skills: dict[str, tuple[SkillBinding, ...]] = Field(default_factory=dict)


class WorkflowModelIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    authentication: AuthenticatedIdentity
    scope: SessionScope | None


@dataclass(frozen=True)
class TerminalDebugContinuation:
    scope: RunScope
    proof: WorkflowResumeProof
    plan: WorkflowDebugPlan
    origin: WorkflowModelIdentity
    model_context: TrustedExecutionContext | None
    report: SchemaDebugReport
    variables: dict[str, JsonValue]


type AuthorizeModelRecovery = Callable[
    [Connection, WorkflowResumeProof, WorkflowModelIdentity], TrustedExecutionContext,
]
type DebugSourceRead = Callable[[Connection, UUID, str], None]


@dataclass(frozen=True)
class ModelWork:
    node_id: str
    lease: JobLease
    inputs: dict[str, JsonValue]
    prompts: dict[str, JsonValue]
    started: int


@dataclass(frozen=True)
class ToolWork:
    node_id: str
    lease: JobLease
    tool_id: str
    inputs: dict[str, JsonValue]
    arguments: dict[str, JsonValue]
    started: int


@dataclass(frozen=True)
class WorkflowToolCallResult:
    call_id: UUID
    tool_id: str
    outcome: str
    http_status: int | None
    duration_ms: int | None
    response: dict[str, JsonValue]
    is_error: bool


type WorkflowToolInvoker = Callable[
    [TrustedExecutionContext, JobLease, str, dict[str, JsonValue]], WorkflowToolCallResult,
]


@dataclass(frozen=True)
class WorkflowModelExecution:
    application_id: UUID
    policy: ApplicationInferencePolicy
    budget_scope_id: UUID
    manifest_id: UUID
    deadline_at: datetime
    attribution: HistoricalAttribution
    agent_tools: dict[str, AgentToolPublication]
    agent_skills: dict[str, tuple[SkillBinding, ...]]

    @property
    def lease_seconds(self) -> int:
        return max(30, self.policy.timeout_seconds + 5)


@dataclass(frozen=True)
class WorkflowModelContinuation:
    work: ModelWork | ToolWork
    execution: WorkflowModelExecution | None
    plan: WorkflowDebugPlan
    report: SchemaDebugReport
    variables: dict[str, JsonValue]
    input_asset: AssetContentView
    output_asset: AssetContentView


@dataclass
class AgentTrace:
    call_ids: list[str]
    observations: list[dict[str, JsonValue]]
    sources: list[tuple[ToolDefinition, WorkflowAgentToolCall]]
    issue: str | None = None
    skill_revisions: tuple[UUID, ...] = ()


class SchemaDebug:
    def __init__(self, runtime: RunService) -> None:
        self.runtime = runtime
        self.model_gateway: ModelGateway | None = None
        self.workflow_tools: WorkflowTools | None = None
        self.tool_invoker: WorkflowToolInvoker | None = None
        self.workflow_skills: SkillResolver | None = None
        self.bind_model_identity: BindModelIdentity | None = None
        runtime.results.registry.require_schema_references((
            SCHEMA_DEBUG_REPORT, SCHEMA_DEBUG_VARIABLES, WORKFLOW_DEBUG_OUTPUT,
        ))
        runtime.results.schema_versions[SCHEMA_DEBUG_REPORT] = "1.0.0"
        runtime.results.schema_versions[WORKFLOW_DEBUG_OUTPUT] = "1.0.0"

    def require_model_plan(
        self, plan: WorkflowDebugPlan, policy: ApplicationInferencePolicy,
        model_read: TrustedExecutionContext, model_context: TrustedExecutionContext,
        application: ApplicationView,
    ) -> None:
        gateway = self.model_gateway
        if gateway is None:
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_MODEL_EXECUTOR_UNAVAILABLE", "当前环境缺少模型调试执行服务",
            )
        expected = policy.primary_model
        model = gateway.registry.get(model_read, expected.resource_id)
        if (
            model.status is not ModelStatus.Enabled or model.active_configuration is None
            or model.active_configuration.revision != expected.version
        ):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_MODEL_NOT_ENABLED", "当前推理策略的固定模型修订尚未启用",
            )
        if plan.review_node_id is not None and self.bind_model_identity is None:
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_MODEL_IDENTITY_UNAVAILABLE", "当前环境缺少模型执行身份服务",
            )
        for key in plan.model_node_ids:
            config = plan.nodes[key].node.configuration
            selected = config.get("模型")
            if isinstance(selected, str) and (reference := VARIABLE.fullmatch(selected.strip())):
                variable = next((item for item in plan.variables if (
                    item.scope == "ENVIRONMENT" and item.type == "llm"
                    and reference[1] == f"env.{item.name}"
                )), None)
                if variable is None or variable.default_value is None:
                    raise AssetFailure(
                        422, "DEBUG_WORKFLOW_MODEL_SELECTION_INVALID", "请登记固定的模型变量",
                    )
                selected = variable.default_value
            if selected and selected not in (
                model.name, str(model.model_id), f"{model.model_id}@{expected.version}",
            ):
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_MODEL_SELECTION_INVALID", "节点模型与固定推理策略不一致",
                )
            temperature = config.get("温度")
            if temperature not in (None, "") and (
                isinstance(temperature, bool) or not isinstance(temperature, (int, float)) and (
                    not isinstance(temperature, str)
                    or not temperature.replace(".", "", 1).isdecimal()
                ) or not 0 <= float(temperature) <= 2
            ):
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_MODEL_TEMPERATURE_INVALID",
                    "模型温度需要为零至二之间的数字",
                )
            if (
                config.get("记忆窗口") not in (None, "", "0", 0)
                or config.get("视觉输入") not in (None, "", "关闭")
                or config.get("推理分离") not in (None, "", "关闭")
                or config.get("输出格式") not in (None, "", "文本", "JSON", "JSON Schema")
                or config.get("结构") not in (None, "") and config.get("输出格式") != "JSON Schema"
            ):
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_MODEL_FEATURE_UNAVAILABLE",
                    "当前模型调试需要文本输入及直接生成的输出",
                )
        gateway.require_workflow_policy(
            model_context, application.application_id, application.definition.budget_scope_id,
            policy, application.definition.processing_region,
        )

    def bind_workflow_skills(
        self, plan: WorkflowDebugPlan, application: ApplicationView,
        context: TrustedExecutionContext,
    ) -> dict[str, tuple[SkillBinding, ...]]:
        planners = {
            key: node.planner for key, node in plan.nodes.items() if node.planner is not None
        }
        if not planners:
            return {}
        resolver = self.workflow_skills
        if resolver is None:
            raise AssetFailure(422, "DEBUG_WORKFLOW_SKILL_UNAVAILABLE", "当前环境缺少 Skill 服务")
        definition = application.definition
        policy = definition.inference_policy
        assert policy is not None
        versions = {item.resource_id: item.version for item in definition.dependency_versions}
        publications: dict[str, tuple[SkillBinding, ...]] = {}
        with resolver.assets.engine.begin() as connection:
            for node_id, planner in planners.items():
                if planner.memory != "关闭":
                    raise AssetFailure(
                        422, "DEBUG_WORKFLOW_AGENT_MEMORY_UNAVAILABLE",
                        "当前环境缺少会话记忆策略执行服务",
                    )
                bindings: list[SkillBinding] = []
                for skill_id, requested in planner.skills:
                    if requested is not None and requested != versions.get(skill_id):
                        raise AssetFailure(
                            422, "DEBUG_WORKFLOW_SKILL_VERSION_INVALID",
                            "节点 Skill 与应用固定修订不一致",
                        )
                    binding = resolver.bind_published(connection, context, skill_id, versions)
                    skill = resolver.load_workflow(connection, context, binding)
                    profile = skill.context_profile
                    if (
                        skill.definition.budget_scope_id != definition.budget_scope_id
                        or profile.budget_scope_id != definition.budget_scope_id
                        or profile.output_reserved_tokens < policy.max_output_tokens
                        or profile.max_context_tokens <= policy.max_output_tokens
                    ):
                        raise AssetFailure(
                            422, "DEBUG_WORKFLOW_SKILL_BUDGET_MISMATCH",
                            "Skill 或上下文容量与应用预算不一致",
                        )
                    if any(
                        (item.resource_id, item.version) != (
                            policy.primary_model.resource_id, policy.primary_model.version,
                        )
                        for item in skill.definition.model_versions
                    ):
                        raise AssetFailure(
                            422, "DEBUG_WORKFLOW_SKILL_MODEL_MISMATCH",
                            "Skill 模型与应用固定修订不一致",
                        )
                    if (
                        skill.definition.tool_versions or skill.definition.knowledge_manifest
                        or profile.resource_versions
                    ):
                        raise AssetFailure(
                            422, "DEBUG_WORKFLOW_SKILL_DEPENDENCY_UNAVAILABLE",
                            "当前环境缺少 Skill 工具或资料适配",
                        )
                    bindings.append(binding)
                publications[node_id] = tuple(bindings)
        return publications

    @staticmethod
    def _asset_matches(application: ApplicationView, asset: AssetContentView, ref: UUID) -> bool:
        return (asset.environment_id, asset.organization_id, asset.content_id) == (
            application.environment_id, application.organization_id, ref,
        ) and (asset.kind, asset.schema_version) == ("APPLICATION_SCHEMA", "1.0.0")

    @staticmethod
    def _report(
        application: ApplicationView, asset: AssetContentView, body: SchemaDebugInput,
    ) -> SchemaDebugReport:
        checksum = application.configuration_checksum
        if (
            checksum is None
            or body.application_revision != application.revision
            or not SchemaDebug._asset_matches(
                application, asset, application.definition.input_schema_ref,
            )
        ):
            raise ValueError("调试需要指定修订的原应用输入 Schema")
        issues = application_schema_issues(asset, body.input) if body.scope == "schema" else []
        return SchemaDebugReport(
            application_revision=application.revision,
            input_schema_ref=asset.content_id,
            input_schema_checksum=asset.checksum,
            configuration_checksum=checksum,
            scenario=body.scenario,
            passed=not issues,
            issues=issues[:50],
            truncated=len(issues) > 50,
        )

    def start(
        self, context: TrustedExecutionContext, application: ApplicationView,
        asset: AssetContentView,
        body: SchemaDebugInput, key: str, request_id: UUID,
        revalidate: Callable[[Connection], None], *,
        workflow: tuple[WorkflowDebugPlan, AssetContentView] | None = None,
        authorities: tuple[TrustedExecutionContext, ...] = (),
        model_context: TrustedExecutionContext | None = None,
        model_identity: WorkflowModelIdentity | None = None,
        agent_skills: dict[str, tuple[SkillBinding, ...]] | None = None,
    ) -> SchemaDebugView:
        agent_skills = agent_skills or {}
        report = self._report(application, asset, body)
        policy = application.definition.inference_policy
        lease_seconds = max(30, policy.timeout_seconds + 5) if policy and model_context else 30
        metadata: dict[str, Any] = {
            "application_revision": report.application_revision, "scenario": report.scenario,
        }
        nodes = None
        review_node_id = None
        publications: dict[str, AgentToolPublication] = {}
        if workflow is not None:
            plan, output_asset = workflow
            if (
                body.scope != "workflow"
                or plan.revision_ref != application.definition.workflow_revision_ref
                or not self._asset_matches(application, output_asset,
                                           application.definition.output_schema_ref)
            ):
                raise ValueError("调试需要当前应用修订固定的工作流和输出 Schema")
            nodes = {key: step.dependencies for key, step in plan.nodes.items()}
            for node_id, node in plan.nodes.items():
                if node.agent is not None:
                    if self.workflow_tools is None:
                        raise AssetFailure(
                            422, "DEBUG_WORKFLOW_TOOL_UNAVAILABLE", "当前环境缺少工具服务",
                        )
                    publications[node_id] = self.workflow_tools.bind(node.agent.tool_ids)
            review_node_id = plan.review_node_id
            workflow_metadata: dict[str, Any] = {
                "revision_ref": str(plan.revision_ref), "checksum": plan.checksum,
                "input_schema_ref": str(asset.content_id),
                "input_schema_checksum": asset.checksum,
                "output_schema_ref": str(output_asset.content_id),
                "output_schema_checksum": output_asset.checksum,
                "routes": [route.model_dump(mode="json") for route in plan.routes],
                "shared_content_ref": (
                    str(plan.shared_content_ref) if plan.shared_content_ref else None
                ),
            }
            if not authorities:
                raise PermissionError("工作流调试需要原应用及来源授权")
            workflow_metadata["resume"] = WorkflowResumeProof(
                graph=plan.source, input_asset=asset, output_asset=output_asset,
                authorities=authorities, agent_tools=publications, agent_skills=agent_skills,
            ).model_dump(mode="json", exclude_unset=True, exclude={
                field for field, values in (
                    ("agent_tools", publications), ("agent_skills", agent_skills),
                ) if not values
            })
            if model_context is not None:
                if policy is None or not plan.model_node_ids:
                    raise ValueError("模型工作流缺少原应用策略或已编译节点")
                workflow_metadata["model_policy"] = policy.model_dump(mode="json")
                workflow_metadata["model_nodes"] = list(plan.model_node_ids)
                workflow_metadata["model_budget_scope_id"] = str(
                    application.definition.budget_scope_id,
                )
            metadata["workflow"] = workflow_metadata
        elif body.scope != "schema":
            raise ValueError("工作流调试需要已获授权的固定工作流")
        manifest = uuid5(
            application.application_id,
            f"{context.environment_id}/{context.organization_id}/{body.scope}-debug/"
            f"{report.application_revision}/{report.configuration_checksum}",
        )
        session_id = body.session_id or uuid5(
            application.application_id, f"schema-debug/{context.initiator_id}/{key}",
        )
        request = CreateRunRequest(
            application_id=application.application_id, manifest_id=manifest,
            input=RunInput1(
                text=(f"调试工作流 · {body.scenario}" if workflow else
                      f"校验应用输入 Schema · {body.scenario}"),
                resource_ids=[], variables=body.input,
            ),
            purpose=context.purpose, deadline_at=body.deadline_at, session_id=session_id,
        )
        work = None
        with self.runtime.engine.begin() as connection:
            if body.session_id is not None:
                if not self._rows(connection, context, session_id=body.session_id, limit=1):
                    raise PermissionError("调试会话不属于当前应用和发起人")
            run = self.runtime.start_schema_debug_in_transaction(
                connection, context, request, key, metadata, application.project_id, revalidate,
                workflow_dependencies=nodes, review_node_id=review_node_id,
            )
            scope = RunScope(run.environment_id, run.organization_id, run.run_id)
            if run.execution_state.value == "Created":
                if model_context is not None and model_identity is None:
                    raise PermissionError("原调试缺少固定的模型授权依据")
                if model_identity is not None:
                    self.store_workflow_identity(connection, scope, model_identity)
                if workflow is None:
                    self._execute(connection, scope, int(run.version), report, request_id)
                else:
                    work = self._execute_workflow(
                        connection, scope, int(run.version), body.input,
                        report, request_id, workflow[0], asset, workflow[1], body.deadline_at,
                        lease_seconds=lease_seconds,
                    )
        if work is not None:
            if workflow is None:
                raise ValueError("工作流调试缺少已编译计划")
            execution: WorkflowModelExecution | None = None
            if workflow[0].model_node_ids:
                if model_context is None or self.model_gateway is None or policy is None:
                    raise ValueError("模型调试缺少当前调用授权和执行服务")
                execution = WorkflowModelExecution(
                    application.application_id, policy,
                    application.definition.budget_scope_id, manifest, body.deadline_at,
                    self._model_attribution(
                        scope, application.revision, model_context, model_identity,
                    ),
                    publications, agent_skills,
                )
            self.complete_models(WorkflowModelContinuation(
                work, execution, workflow[0], report, body.input, asset, workflow[1],
            ), model_context or context, request_id, revalidate, actor_context=context)
        with self.runtime.engine.begin() as connection:
            rows = self._rows(connection, context, run_id=run.run_id, limit=1)
            if len(rows) != 1:
                raise ValueError("调试请求与原运行范围不一致")
            return self._view(connection, context, rows[0])

    def execute_evaluation_sample(
        self, connection: Connection, context: TrustedExecutionContext,
        parent: JobLease, parent_context: TrustedExecutionContext, request: CreateRunRequest,
        project_id: UUID, sample_id: UUID, plan: WorkflowDebugPlan,
        input_asset: AssetContentView, output_asset: AssetContentView,
        configuration_checksum: str, authorities: tuple[TrustedExecutionContext, ...],
        source: AssetContentView,
    ) -> tuple[UUID, UUID, str, SchemaDebugReport] | None:
        if plan.model_node_ids:
            raise ValueError("样本执行缺少模型执行能力")
        proof: dict[str, Any] = {
            "revision_ref": str(plan.revision_ref), "checksum": plan.checksum,
            "input_schema_ref": str(input_asset.content_id),
            "output_schema_ref": str(output_asset.content_id),
            "output_schema_checksum": output_asset.checksum,
            "routes": [route.model_dump(mode="json") for route in plan.routes],
        }
        if plan.review_node_id is not None:
            if not authorities:
                raise PermissionError("样本人工决定需要固定的原执行授权")
            proof["shared_content_ref"] = (
                str(plan.shared_content_ref) if plan.shared_content_ref else None
            )
            proof["resume"] = WorkflowResumeProof(
                graph=plan.source, input_asset=input_asset, output_asset=output_asset,
                authorities=authorities,
                sample_source=WorkflowSampleSource(content_ref=source.content_id,
                                                   checksum=source.checksum),
            ).model_dump(mode="json", exclude_unset=True)
        run = self.runtime.start_evaluation_sample_in_transaction(
            connection, context, parent, parent_context, request, project_id, sample_id, proof,
            {name: node.dependencies for name, node in plan.nodes.items()},
            application_revision=plan.source.application_revision,
            review_node_id=plan.review_node_id,
        )
        scope = RunScope(run.environment_id, run.organization_id, run.run_id)
        if run.execution_state.value == "Created":
            report = SchemaDebugReport(
                application_revision=plan.source.application_revision,
                input_schema_ref=input_asset.content_id, input_schema_checksum=input_asset.checksum,
                configuration_checksum=configuration_checksum, scenario="standard", passed=False,
                issues=[], truncated=False,
            )
            work = self._execute_workflow(
                connection, scope, int(run.version), request.input.variables, report, sample_id,
                plan, input_asset, output_asset, request.deadline_at,
            )
            if work is not None:
                raise ValueError("当前样本执行产生了未登记的异步任务")
        state = self.runtime.stream.snapshot(connection, scope).run.execution_state.value
        if state == "WaitingHuman":
            return None
        ref = uuid5(scope.run_id, SCHEMA_DEBUG_NODE)
        if state in {"Rejected", "Cancelled", "Expired"}:
            wait_id = connection.execute(text("""
                SELECT wait_id FROM runtime.wait WHERE environment_id=:environment_id
                  AND organization_id=:organization_id AND run_id=:run_id AND status=:status
                  AND document->>'wake_condition_ref'='workflow-debug-review'
            """), {**scope.parameters(), "status": state}).scalar_one()
            ref = self._review_report_ref(wait_id)
        result = self.runtime.results.read(connection, scope, ref)
        if str(result.schema_id) != SCHEMA_DEBUG_REPORT:
            raise ValueError("样本运行没有匹配的终态结果")
        return scope.run_id, ref, state, SchemaDebugReport.model_validate(result.content)

    def schedule_published_workflow(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest,
        key: str, project_id: UUID, plan: WorkflowDebugPlan, input_asset: AssetContentView,
        output_asset: AssetContentView, *, authorities: tuple[TrustedExecutionContext, ...],
        origin: WorkflowModelIdentity | None, trigger: TriggerPublication | None = None,
        release_definition: dict[str, Any] | None = None,
    ) -> RunView:
        if plan.model_node_ids and self.model_gateway is None:
            raise ValueError("当前发布需要模型执行器")
        event = None
        if trigger is not None:
            event = authenticated_trigger_event(connection, context, request, trigger)
        variables = trigger_workflow_variables(request.input.variables, event)
        prepared, invalid = plan.prepare_input(variables)
        if invalid or application_schema_issues(input_asset, prepared):
            raise ValueError("运行输入未通过当前发布的 Schema 校验")
        proof: dict[str, Any] = {
            "revision_ref": str(plan.revision_ref), "checksum": plan.checksum,
            "input_schema_ref": str(input_asset.content_id),
            "input_schema_checksum": input_asset.checksum,
            "output_schema_ref": str(output_asset.content_id),
            "output_schema_checksum": output_asset.checksum,
            "routes": [route.model_dump(mode="json") for route in plan.routes],
        }
        if plan.model_node_ids:
            if (
                release_definition is None
                or release_definition.get("inference_policy") is None
                or release_definition.get("budget_scope_id") is None
            ):
                raise ValueError("当前发布缺少模型推理策略或预算范围")
            proof["model_policy"] = release_definition["inference_policy"]
            proof["model_nodes"] = list(plan.model_node_ids)
            proof["model_budget_scope_id"] = str(release_definition["budget_scope_id"])
        if plan.review_node_id is not None or trigger is not None:
            if origin is None or context not in authorities:
                raise PermissionError("后台工作流需要固定的原应用执行授权")
            proof["shared_content_ref"] = (
                str(plan.shared_content_ref) if plan.shared_content_ref else None
            )
            proof["resume"] = WorkflowResumeProof(
                graph=plan.source, input_asset=input_asset, output_asset=output_asset,
                authorities=authorities,
            ).model_dump(mode="json", exclude_unset=True)
        run = self.runtime.start_published_workflow_in_transaction(
            connection, context, request, key, project_id, proof,
            {name: node.dependencies for name, node in plan.nodes.items()},
            application_revision=plan.source.application_revision, trigger=trigger,
        )
        if run.execution_state.value != "Created":
            return run
        scope = RunScope(run.environment_id, run.organization_id, run.run_id)
        if origin is not None:
            self.store_workflow_identity(connection, scope, origin)
        return self.runtime.activate(
            scope, int(run.version), authorized=True, connection=connection,
        )

    def execute_published_workflow(
        self, connection: Connection, scope: RunScope, request: CreateRunRequest,
        plan: WorkflowDebugPlan, input_asset: AssetContentView, output_asset: AssetContentView,
        configuration_checksum: str, *, trigger_event: TriggerRunEvent | None = None,
    ) -> RunView:
        current = self.runtime.stream.locked_run(connection, scope)
        if current["status"] != "Running":
            return self.runtime.stream.snapshot(connection, scope).run
        report = SchemaDebugReport(
            application_revision=plan.source.application_revision,
            input_schema_ref=input_asset.content_id, input_schema_checksum=input_asset.checksum,
            configuration_checksum=configuration_checksum, scenario="standard", passed=False,
            issues=[], truncated=False,
        )
        work = self._execute_workflow(
            connection, scope, current["version"],
            trigger_workflow_variables(request.input.variables, trigger_event), report,
            scope.run_id, plan, input_asset, output_asset, request.deadline_at, continuing=True,
            queue=PUBLISHED_WORKFLOW_QUEUE,
        )
        if work is not None:
            raise ValueError("当前发布产生未登记的异步任务")
        return self.runtime.stream.snapshot(connection, scope).run

    def start_published_work(
        self, connection: Connection, scope: RunScope, request: CreateRunRequest,
        plan: WorkflowDebugPlan, input_asset: AssetContentView, output_asset: AssetContentView,
        configuration_checksum: str, *, trigger_event: TriggerRunEvent | None = None,
        lease_seconds: int = 30,
    ) -> tuple[RunView, ModelWork | ToolWork | None, SchemaDebugReport]:
        current = self.runtime.stream.locked_run(connection, scope)
        report = SchemaDebugReport(
            application_revision=plan.source.application_revision,
            input_schema_ref=input_asset.content_id, input_schema_checksum=input_asset.checksum,
            configuration_checksum=configuration_checksum, scenario="standard", passed=False,
            issues=[], truncated=False,
        )
        if current["status"] != "Running":
            return self.runtime.stream.snapshot(connection, scope).run, None, report
        work = self._execute_workflow(
            connection, scope, current["version"],
            trigger_workflow_variables(request.input.variables, trigger_event), report,
            scope.run_id, plan, input_asset, output_asset, request.deadline_at, continuing=True,
            lease_seconds=lease_seconds, queue=PUBLISHED_WORKFLOW_QUEUE,
        )
        return self.runtime.stream.snapshot(connection, scope).run, work, report

    def complete_models(
        self, continuation: WorkflowModelContinuation, model_context: TrustedExecutionContext,
        request_id: UUID, revalidate: Callable[[Connection], bool | None], *,
        actor_context: TrustedExecutionContext | None = None,
        queue: str = SCHEMA_DEBUG_QUEUE,
    ) -> None:
        work: ModelWork | ToolWork | None = continuation.work
        execution, plan, report = continuation.execution, continuation.plan, continuation.report
        first = continuation.work.lease
        scope = RunScope(first.environment_id, first.organization_id, first.run_id)
        tool_actor = actor_context or model_context
        deadline_at = execution.deadline_at if execution is not None else datetime.now(UTC) + timedelta(minutes=10)
        lease_seconds = execution.lease_seconds if execution is not None else 30
        while work is not None:
            if isinstance(work, ToolWork):
                invoker = self.tool_invoker
                if invoker is None:
                    raise AssetFailure(
                        422, "DEBUG_WORKFLOW_TOOL_UNAVAILABLE", "当前环境缺少工具执行服务",
                    )
                tool_result = invoker(tool_actor, work.lease, work.tool_id, work.arguments)
                with self.runtime.engine.begin() as connection:
                    set_scope(connection, scope)
                    if revalidate(connection) is False:
                        return
                    if not self._commit_tool(
                        connection, scope, work, report, plan, request_id, tool_result,
                    ):
                        return
                    work = self._execute_workflow(
                        connection, scope, work.lease.run_version, continuation.variables, report,
                        request_id, plan, continuation.input_asset, continuation.output_asset,
                        deadline_at, continuing=True, lease_seconds=lease_seconds, queue=queue,
                    )
                continue
            if execution is None:
                raise ValueError("模型执行缺少模型配置上下文")
            node = plan.nodes[work.node_id]
            agent_trace = None
            if node.planner is not None:
                agent_trace = AgentTrace([], [], [])
                result = self._invoke_planner(
                    model_context, work, execution, node.planner, revalidate, agent_trace,
                )
            elif node.agent is None:
                result = self._invoke_model(
                    model_context, work, execution, node, revalidate,
                )
            else:
                agent_trace = AgentTrace([], [], [])
                result = self._invoke_agent(
                    model_context, work, execution, node.agent, revalidate, agent_trace,
                )
            if result is None:
                return
            with self.runtime.engine.begin() as connection:
                set_scope(connection, scope)
                if revalidate(connection) is False:
                    return
                if agent_trace is not None and agent_trace.sources and result[1] is not None:
                    tools = self.workflow_tools
                    assert tools is not None
                    if not tools.sources_current(
                        connection, model_context, agent_trace.sources, work.inputs,
                    ):
                        agent_trace.issue = "agent_tool_denied"
                        result = (result[0], None)
                if not self._commit_model(
                    connection, scope, work, report, plan, request_id, result, agent_trace,
                ):
                    return
                work = self._execute_workflow(
                    connection, scope, work.lease.run_version, continuation.variables, report,
                    request_id, plan, continuation.input_asset, continuation.output_asset,
                    execution.deadline_at, continuing=True, lease_seconds=execution.lease_seconds,
                    queue=queue,
                )

    def prepare_terminal_workflow(
        self, connection: Connection, scope: RunScope, original: dict[str, Any],
        context: TrustedExecutionContext, identity: IdentityService, origin: WorkflowModelIdentity,
    ) -> TerminalDebugContinuation:
        workflow = original["admission"]["schema_debug"].get("workflow")
        if workflow is None:
            raise PermissionError("当前调试记录没有可继续执行的工作流")
        if workflow.get("resume") is None:
            raise DebugContinuationEvidenceUnavailable("原调试未保存固定工作流执行依据")
        proof, plan = self.fixed_workflow(original)
        previous = self.read_model_identity(connection, scope)
        if previous is not None and previous.scope is not None:
            selected = origin.scope
            if selected is None or (selected.membership_id, selected.position_id) != (
                previous.scope.membership_id, previous.scope.position_id,
            ):
                raise PermissionError("继续调试需要原发起岗位")
        actor = check_workflow_authority(
            identity, connection, scope, context.purpose, proof.authorities,
            origin.authentication, origin.scope,
        )
        if isinstance(actor, IdentityFailure):
            raise actor
        (row,) = self._rows(connection, context, run_id=scope.run_id, limit=1)
        report = self._view(connection, context, row).report
        if report.input_schema_checksum != proof.input_asset.checksum:
            raise PermissionError("原调试输入 Schema 与固定版本不一致")
        return TerminalDebugContinuation(
            scope, proof, plan, origin, actor,
            report.model_copy(update={"passed": False, "issues": [], "truncated": False,
                                      "workflow": None}),
            original["input"]["variables"],
        )

    def start_terminal_workflow(
        self, connection: Connection, scope: RunScope, run: RunView,
        fixed: TerminalDebugContinuation, request_id: UUID,
        context: TrustedExecutionContext,
    ) -> WorkflowModelContinuation | None:
        if run.execution_state.value != "Running":
            raise PermissionError("关联调试没有可继续执行的步骤")
        execution = None
        if fixed.plan.model_node_ids:
            gateway = self.model_gateway
            if gateway is None or fixed.model_context is None or self.bind_model_identity is None:
                raise PermissionError("关联调试缺少当前模型调用服务")
            if gateway.has_unresolved_workflow_call(context, fixed.scope.run_id):
                raise DebugContinuationReceiptRequired("原调试仍有待核对的模型调用")
            current = self.runtime.stream.locked_run(connection, scope)
            execution = self._fixed_model_execution(scope, current, fixed.proof, fixed.origin)
        self.store_workflow_identity(connection, scope, fixed.origin)
        connection.execute(text("""
            INSERT INTO runtime.workflow_session_snapshot
                (environment_id,organization_id,run_id,version,variables,created_by)
            SELECT environment_id,organization_id,:run_id,version,variables,created_by
            FROM runtime.workflow_session_snapshot
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND run_id=:original
        """), {**scope.parameters(), "original": fixed.scope.run_id})
        work = self._execute_workflow(
            connection, scope, int(run.version), fixed.variables, fixed.report, request_id,
            fixed.plan, fixed.proof.input_asset, fixed.proof.output_asset, run.deadline_at,
            continuing=True, lease_seconds=execution.lease_seconds if execution else 30,
        )
        if work is None:
            return None
        if execution is None:
            raise PermissionError("关联调试缺少当前模型调用授权")
        return WorkflowModelContinuation(
            work, execution, fixed.plan, fixed.report, fixed.variables,
            fixed.proof.input_asset, fixed.proof.output_asset,
        )

    def resume_model(
        self, context: TrustedExecutionContext, run_id: UUID, request_id: UUID,
        read_guard: Callable[[Connection], None], source_read: DebugSourceRead,
        authorize: AuthorizeModelRecovery,
    ) -> SchemaDebugView:
        if context.action != "application.debug":
            raise PermissionError("当前主体没有应用调试权限")
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        continuation = None
        with self.runtime.engine.begin() as connection:
            debug_row = self._recovery_row(connection, scope, context, read_guard, source_read)
            if debug_row["status"] != "Running":
                return self._view(connection, context, debug_row)
            run = self.runtime.stream.locked_run(connection, scope)
            if run["status"] != "Running":
                current = self._recovery_row(connection, scope, context, read_guard, source_read)
                return self._view(connection, context, current)
            if run["deadline_at"] <= datetime.now(UTC):
                self.runtime.expire_in_transaction(connection, scope, run["version"])
                current = self._recovery_row(connection, scope, context, read_guard, source_read)
                return self._view(connection, context, current)
            candidate = self._interrupted_model(connection, scope, run)
            if candidate is None:
                return self._view(connection, context, debug_row)
            proof, plan = self.fixed_workflow(run)
            binding = self.read_model_identity(connection, scope)
            if binding is None or self.model_gateway is None:
                raise PermissionError("原调试缺少模型恢复所需的执行依据")
            actor = authorize(connection, proof, binding)

            def revalidate(current_connection: Connection) -> None:
                current = authorize(current_connection, proof, binding)
                if current.model_copy(update={"checked_at": actor.checked_at}) != actor:
                    raise PermissionError("原调试模型执行权限已经变化")

            continuation = self._prepare_model_recovery(
                connection, scope, run, candidate, uuid5(scope.environment_id, SCHEMA_DEBUG_QUEUE),
                request_id, proof, plan, binding,
            )
        if continuation is not None:
            self.complete_models(continuation, actor, request_id, revalidate)
        with self.runtime.engine.begin() as connection:
            return self._view(connection, context, self._recovery_row(
                connection, scope, context, read_guard, source_read,
            ))

    @staticmethod
    def _interrupted_model(
        connection: Connection, scope: RunScope, run: dict[str, Any],
    ) -> RowMapping | None:
        metadata = run["admission"]["schema_debug"].get("workflow")
        if metadata is None or not metadata.get("model_nodes"):
            return None
        return connection.execute(text("""
            SELECT j.job_id,j.fence,s.node_key FROM runtime.job j
            JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id)
            WHERE j.environment_id=:environment_id AND j.organization_id=:organization_id
              AND j.run_id=:run_id AND j.queue=:queue AND j.status='Leased'
              AND s.status='Running' AND j.lease_until<=statement_timestamp()
              AND s.node_key=ANY(:nodes)
        """), {
            **scope.parameters(), "queue": SCHEMA_DEBUG_QUEUE, "nodes": metadata["model_nodes"],
        }).mappings().one_or_none()

    def _prepare_model_recovery(
        self, connection: Connection, scope: RunScope, run: dict[str, Any], candidate: RowMapping,
        owner: UUID, request_id: UUID, proof: WorkflowResumeProof, plan: WorkflowDebugPlan,
        binding: WorkflowModelIdentity,
    ) -> WorkflowModelContinuation | None:
        execution = self._fixed_model_execution(scope, run, proof, binding)
        receipt_ref = uuid5(candidate["job_id"], f"model/{candidate['fence']}")
        receipt = self.runtime.results.read(connection, scope, receipt_ref)
        report = SchemaDebugReport.model_validate(receipt.content)
        if (
            report.workflow is None
            or report.workflow.checksum != plan.checksum
            or report.input_schema_checksum != proof.input_asset.checksum
            or not any(step.node_id == candidate["node_key"] and step.state == "Running"
                       for step in report.workflow.steps)
        ):
            raise PermissionError("原模型恢复检查点与当前步骤不一致")
        lease = self.runtime.claim_step(
            scope, SCHEMA_DEBUG_QUEUE, owner, execution.lease_seconds,
            connection=connection, job_id=candidate["job_id"],
        )
        if lease is None:
            return None
        variables = cast(dict[str, JsonValue], run["input"]["variables"])
        work = self._execute_workflow(
            connection, scope, run["version"], variables, report, request_id,
            plan, proof.input_asset, proof.output_asset, execution.deadline_at,
            continuing=True, lease_seconds=execution.lease_seconds, first_lease=lease,
        )
        if work is None:
            return None
        return WorkflowModelContinuation(
            work, execution, plan, report, variables, proof.input_asset, proof.output_asset,
        )

    def recover_model_once(
        self, environment_id: UUID, organization_id: UUID, owner: UUID, identity: IdentityService,
    ) -> bool:
        bind = self.bind_model_identity
        gateway = self.model_gateway
        if bind is None or gateway is None:
            raise ValueError("调试模型 Worker 缺少运行配置")
        classified = gateway.mark_terminal_workflow_call_unknown(environment_id, organization_id)
        with self.runtime.engine.begin() as connection:
            partition = RunScope(environment_id, organization_id, owner)
            set_scope(connection, partition)
            candidates = connection.execute(text("""
                SELECT r.run_id FROM runtime.run r
                JOIN runtime.workflow_model_identity i USING(environment_id,organization_id,run_id)
                JOIN runtime.job j USING(environment_id,organization_id,run_id)
                JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id)
                WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
                  AND r.status='Running' AND j.queue=:queue AND j.status='Leased'
                  AND s.status='Running' AND j.lease_until<=statement_timestamp()
                  AND (r.admission->'schema_debug'->'workflow'->'model_nodes') ? s.node_key
                ORDER BY j.lease_until,j.job_id
            """), {**partition.parameters(), "queue": SCHEMA_DEBUG_QUEUE}).scalars().all()
        for run_id in candidates:
            if self._recover_background_model(
                RunScope(environment_id, organization_id, run_id), owner, identity, bind,
            ):
                return True
        return classified

    def _recover_background_model(
        self, scope: RunScope, owner: UUID, identity: IdentityService, bind: BindModelIdentity,
    ) -> bool:
        request_id = uuid4()
        with self.runtime.engine.begin() as connection:
            set_scope(connection, scope)
            locked = connection.execute(text("""
                SELECT * FROM runtime.run WHERE environment_id=:environment_id
                  AND organization_id=:organization_id AND run_id=:run_id AND status='Running'
                FOR UPDATE SKIP LOCKED
            """), scope.parameters()).mappings().one_or_none()
            if locked is None:
                return False
            run = dict(locked)
            candidate = self._interrupted_model(connection, scope, run)
            if candidate is None:
                return False
            if run["deadline_at"] <= datetime.now(UTC):
                self.runtime.expire_in_transaction(connection, scope, run["version"])
                return True
            proof, plan = self.fixed_workflow(run)
            binding = self.read_model_identity(connection, scope)
            if binding is None:
                raise PermissionError("原调试缺少固定的模型授权依据")
            actor = check_workflow_authority(
                identity, connection, scope, run["purpose"], proof.authorities,
                binding.authentication, binding.scope,
            )
            if not isinstance(actor, TrustedExecutionContext):
                return False
            continuation = self._prepare_model_recovery(
                connection, scope, run, candidate, owner, request_id, proof, plan, binding,
            )
        if continuation is None:
            return False

        eligible = True

        def revalidate(current_connection: Connection) -> bool:
            nonlocal eligible
            current = check_workflow_authority(
                identity, current_connection, scope, actor.purpose, proof.authorities,
                binding.authentication, binding.scope,
            )
            eligible = eligible and isinstance(current, TrustedExecutionContext) and (
                current.model_copy(update={"checked_at": actor.checked_at}) == actor
            )
            return eligible

        with bind(binding.authentication):
            self.complete_models(continuation, actor, request_id, revalidate)
        return True

    def _recovery_row(
        self, connection: Connection, scope: RunScope, context: TrustedExecutionContext,
        guard: Callable[[Connection], None], source_read: DebugSourceRead,
    ) -> RowMapping:
        set_scope(connection, scope)
        guard(connection)
        rows = self._rows(connection, context, limit=1, run_id=scope.run_id)
        if len(rows) != 1:
            raise LookupError("当前应用范围没有该原调试运行")
        self._require_sources(connection, rows[0]["workflow"], source_read)
        return rows[0]

    def original_model_call(
        self, context: TrustedExecutionContext, run_id: UUID, call_id: UUID,
        read_guard: Callable[[Connection], None], source_read: DebugSourceRead,
        authorize: AuthorizeModelRecovery, *, query: tuple[str, str] | None = None,
    ) -> ModelCallView:
        if context.action != "application.debug" or self.model_gateway is None:
            raise PermissionError("当前主体没有应用模型调试权限")
        gateway = self.model_gateway
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        with self.runtime.engine.begin() as connection:
            row = self._recovery_row(connection, scope, context, read_guard, source_read)
            workflow = row["workflow"]
            if workflow is None or "resume" not in workflow or not workflow.get("model_nodes"):
                raise ModelUnavailable("原调试没有已登记的模型调用")
            proof = WorkflowResumeProof.model_validate(workflow["resume"])
            binding = self.read_model_identity(connection, scope)
            if binding is None:
                raise PermissionError("原调试缺少固定的模型授权依据")
        model = next((
            source for source in proof.authorities if source.action == "model.call"
        ), None)
        if model is None:
            raise PermissionError("原调试缺少固定的模型调用授权")

        def access(connection: Connection) -> tuple[TrustedExecutionContext, ModelCallView]:
            set_scope(connection, scope)
            read_guard(connection)
            self._require_sources(connection, workflow, source_read)
            actor = authorize(connection, proof, binding)
            return actor, gateway.read_workflow_call(
                connection, actor, context.resource_id, run_id, call_id, model.resource_id,
            )

        if query is not None:
            version, key = query
            return gateway.reconcile_original_receipt(call_id, version, key, access, workflow=True)
        with gateway.engine.begin() as connection:
            return access(connection)[1]

    @staticmethod
    def _model_attribution(
        scope: RunScope, application_revision: str, original: TrustedExecutionContext,
        binding: WorkflowModelIdentity | None,
    ) -> HistoricalAttribution:
        selected = binding.scope if binding is not None else None
        return HistoricalAttribution(
            organization_snapshot_ref=scope.run_id, initiator_id=original.initiator_id,
            principal_kind="EMPLOYEE",
            membership_id=selected.membership_id if selected else None,
            position_id=selected.position_id if selected else None,
            department_id=original.department_id,
            responsible_employee_id=original.responsible_employee_id,
            cost_center_id=original.cost_center_id, source_ref=scope.run_id,
            source_version=application_revision, captured_at=original.checked_at,
        )

    def _execute(
        self, connection: Connection, scope: RunScope, version: int,
        report: SchemaDebugReport, request_id: UUID,
    ) -> None:
        self.runtime.activate(scope, version, authorized=True, connection=connection)
        lease = self._claim(connection, scope)
        self._commit_report(connection, scope, lease, report, request_id)

    def _claim(
        self, connection: Connection, scope: RunScope, lease_seconds: int = 30,
        *, queue: str = SCHEMA_DEBUG_QUEUE,
    ) -> JobLease:
        lease = self.runtime.claim_step(
            scope, queue, uuid5(scope.environment_id, queue),
            lease_seconds, connection=connection,
        )
        if lease is None:
            raise ValueError("当前工作流未取得节点执行租约")
        return lease

    def _execute_workflow(
        self, connection: Connection, scope: RunScope, version: int,
        variables: dict[str, JsonValue],
        report: SchemaDebugReport, request_id: UUID, plan: WorkflowDebugPlan,
        input_asset: AssetContentView, output_asset: AssetContentView, deadline_at: datetime,
        *, cleared_wait: WaitResult | None = None, continuing: bool = False,
        lease_seconds: int = 30,
        first_lease: JobLease | None = None,
        queue: str = SCHEMA_DEBUG_QUEUE,
    ) -> ModelWork | ToolWork | None:
        if cleared_wait is None and not continuing:
            self.runtime.activate(scope, version, authorized=True, connection=connection)
        terminal_ref = uuid5(scope.run_id, SCHEMA_DEBUG_NODE)
        result = report.workflow or WorkflowDebugResult(
            revision_ref=plan.revision_ref, checksum=plan.checksum,
            output_schema_ref=output_asset.content_id, output_schema_checksum=output_asset.checksum,
            output=None, failed_at=None, steps=[],
        )
        report.workflow = result
        trace = {step.node_id: step for step in result.steps} or {
            node_id: WorkflowDebugStep(
                node_id=node_id, title=plan.nodes[node_id].node.title,
                node_kind=plan.nodes[node_id].node.kind,
                state="Pending", result_ref=None, elapsed_ms=None,
            )
            for node_id in plan.nodes
        }
        outputs = {
            step.node_id: step.result_ref for step in trace.values()
            if step.state == "Succeeded" and step.result_ref is not None
        }
        inherited = self.runtime.inherited_workflow_steps(connection, scope)
        system: dict[str, JsonValue] = {}
        if "sys" in plan.namespace_names:
            identity = connection.execute(text("""
                SELECT initiator_id,session_id,application_id FROM runtime.run
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND run_id=:run_id
            """), scope.parameters()).one()
            system.update(
                user_id=str(identity.initiator_id), session_id=str(identity.session_id),
                application_id=str(identity.application_id),
                organization_id=str(scope.organization_id),
                run_id=str(scope.run_id),
            )
        session = (
            WorkflowSession.load(connection, scope) if "conversation" in plan.namespace_names
            else None
        )
        scoped_values = plan.scoped_values(system, session.variables if session else None)
        output: dict[str, JsonValue] | None
        for _ in plan.nodes:
            lease = first_lease or self._claim_workflow(
                connection, scope, plan.review_node_id is not None, lease_seconds, queue=queue,
            )
            first_lease = None
            started = monotonic_ns()
            node_id = connection.execute(text("""
                SELECT node_key FROM runtime.step WHERE environment_id=:environment_id
                  AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step
            """), {**scope.parameters(), "step": lease.step_id}).scalar_one()
            step = plan.nodes[node_id]
            terminal = node_id == plan.terminal_id
            if node_id == plan.start_id:
                inputs = variables
                prepared, invalid = plan.prepare_input(variables)
                issues = [
                    SchemaDebugIssue(path=[field], keyword=keyword) for field, keyword in invalid
                ]
                if not issues:
                    issues = application_schema_issues(input_asset, prepared)
                output = None if issues else prepared
            else:
                references = step.references
                referenced_nodes = {item.node_id for item in references.values()}
                sources = {
                    key: self._read_workflow_output(connection, scope, outputs[key])["variables"]
                    for key in referenced_nodes if key in outputs
                }
                for key in referenced_nodes & inherited.keys():
                    saved = self._read_inherited_output(connection, scope, inherited[key])
                    sources[key] = saved["variables"]
                used_namespaces = referenced_nodes & scoped_values.keys()
                sources.update({key: scoped_values[key] for key in used_namespaces})
                if step.aggregation is None:
                    inputs, output, missing = step.evaluate(sources)
                    issues = [
                        SchemaDebugIssue(path=[node_id, reference], keyword="reference")
                        for reference in missing
                    ]
                else:
                    states: dict[str, str] = {
                        row.node_key: row.status for row in connection.execute(text("""
                            SELECT node_key,status FROM runtime.step
                            WHERE environment_id=:environment_id
                              AND organization_id=:organization_id AND run_id=:run_id
                              AND node_key=ANY(:sources)
                        """), {**scope.parameters(), "sources": list(referenced_nodes)})
                    }
                    states.update(dict.fromkeys(used_namespaces, "Succeeded"))
                    states.update(dict.fromkeys(referenced_nodes & inherited.keys(), "Succeeded"))
                    inputs, output, invalid = step.aggregation.evaluate(
                        references, sources, states,
                    )
                    issues = [
                        SchemaDebugIssue(path=[node_id, field], keyword=keyword)
                        for field, keyword in invalid
                    ]
                if step.assignment is not None and output is not None:
                    if session is None:
                        raise ValueError("会话变量写入需要原运行快照")
                    name = step.assignment.variable.name
                    values = scoped_values["conversation"]
                    valid, value = step.assignment.apply(values.get(name), output["value"])
                    if not valid:
                        issues = [SchemaDebugIssue(path=[node_id, name], keyword="assignment_type")]
                        output = None
                    elif not session.update(connection, name, value):
                        issues = [SchemaDebugIssue(path=[node_id, name], keyword="session_version")]
                        output = None
                    else:
                        values[name] = value
                        output = {"value": value}
                if step.list_operation is not None and output is not None:
                    filtered = step.list_operation.apply(output["items"])
                    if isinstance(filtered, tuple):
                        issues = [SchemaDebugIssue(path=[node_id, *filtered], keyword="type")]
                        output = None
                    else:
                        output = {"items": filtered}
                if step.condition is not None and output is not None:
                    branch = step.condition.decide(output["value"])
                    output.update(
                        operator=step.condition.operation, compare_to=step.condition.operand,
                    )
                    if branch is None:
                        issues = [SchemaDebugIssue(path=[node_id, "value"], keyword="comparison")]
                    else:
                        output["branch"] = branch
                if step.review is not None and output is not None:
                    if cleared_wait is None:
                        prompt = output["prompt"]
                        if isinstance(prompt, str) and 1 <= len(prompt.strip()) <= 2000:
                            self._wait_for_review(
                                connection, scope, lease, plan, report, result, trace,
                                inputs, prompt, step.review, deadline_at,
                                (monotonic_ns() - started) // 1_000_000,
                            )
                            return
                        issues = [SchemaDebugIssue(path=[node_id, "prompt"], keyword="prompt")]
                    else:
                        if (
                            cleared_wait.step_id != lease.step_id
                            or cleared_wait.decision_ref is None
                        ):
                            raise PermissionError("复核决定与当前步骤不一致")
                        output = {
                            "decision": "APPROVE", "decision_ref": str(cleared_wait.decision_ref),
                        }
                if step.node.kind in MODEL_KINDS and output is not None:
                    state = trace[node_id]
                    state.state, state.input = "Running", inputs
                    report.passed = False
                    self._finish_trace(connection, scope, plan, result, trace, failed=False)
                    self.runtime.results.save(
                        connection, scope, result_ref=uuid5(lease.job_id, f"model/{lease.fence}"),
                        resource_type="step_output", object_id=lease.step_id,
                        version=lease.step_version, schema_id=SCHEMA_DEBUG_REPORT,
                        schema_version="1.0.0",
                        content=report.model_dump(mode="json", exclude_unset=True),
                    )
                    return ModelWork(node_id, lease, inputs, output, started)
                if step.tool_node is not None and output is not None:
                    arguments: dict[str, JsonValue] = {**step.tool_node.static_arguments, **output}
                    state = trace[node_id]
                    state.state, state.input = "Running", inputs
                    report.passed = False
                    self._finish_trace(connection, scope, plan, result, trace, failed=False)
                    self.runtime.results.save(
                        connection, scope, result_ref=uuid5(lease.job_id, f"tool/{lease.fence}"),
                        resource_type="step_output", object_id=lease.step_id,
                        version=lease.step_version, schema_id=SCHEMA_DEBUG_REPORT,
                        schema_version="1.0.0",
                        content=report.model_dump(mode="json", exclude_unset=True),
                    )
                    return ToolWork(node_id, lease, step.tool_node.tool_id, inputs, arguments, started)
                if terminal and output is not None:
                    issues = application_schema_issues(output_asset, output)
            duration = (monotonic_ns() - started) // 1_000_000
            if terminal or issues:
                report.passed = not issues
                report.issues = issues[:50]
                report.truncated = len(issues) > 50
                if issues:
                    if node_id == plan.start_id:
                        result.failed_at = "input"
                    else:
                        result.failed_at = "output" if terminal else "node"
                result.output = output if terminal else None
                trace[node_id] = WorkflowDebugStep(
                    node_id=node_id, title=step.node.title,
                    node_kind=step.node.kind,
                    state="Failed" if issues else "Succeeded",
                    result_ref=terminal_ref, elapsed_ms=duration, input=inputs, output=output,
                )
                self._finish_trace(connection, scope, plan, result, trace, failed=bool(issues))
                self._commit_report(connection, scope, lease, report, request_id)
                return
            if output is None:
                raise ValueError("工作流节点没有可保存的执行结果")
            ref = uuid5(scope.run_id, f"workflow-node/{node_id}")
            self.runtime.results.save(
                connection, scope, result_ref=ref, resource_type="step_output",
                object_id=lease.step_id, version=lease.step_version + 1,
                schema_id=WORKFLOW_DEBUG_OUTPUT, schema_version="1.0.0",
                content={"input": inputs, "variables": output},
            )
            self.runtime.commit_step_in_transaction(connection, lease, ref, lease.run_version)
            outputs[node_id] = ref
            trace[node_id] = WorkflowDebugStep(
                node_id=node_id, title=step.node.title, state="Succeeded",
                node_kind=step.node.kind,
                result_ref=ref, elapsed_ms=duration,
            )
            if step.review is not None and cleared_wait is not None:
                trace[node_id].wait_id = cleared_wait.wait_id
                trace[node_id].decision_ref = cleared_wait.decision_ref
        raise ValueError("工作流执行缺少终点")

    def _invoke_model(
        self, context: TrustedExecutionContext, work: ModelWork, execution: WorkflowModelExecution,
        node: WorkflowDebugNode,
        revalidate: Callable[[Connection], bool | None],
    ) -> tuple[ModelCallView, AgentModelOutput | None] | None:
        configuration = node.node.configuration
        requested_temperature = configuration.get("温度")
        temperature = (
            float(str(requested_temperature))
            if requested_temperature not in (None, "") else execution.policy.temperature
        )
        payload = {
            **work.prompts, "temperature": temperature,
            "format": configuration.get("输出格式") or "文本",
        }
        if node.model_output_schema is not None:
            payload["output_schema"] = node.model_output_schema
        if node.node.kind in STRUCTURED_MODEL_KINDS:
            payload.update(format="JSON Schema", workflow_operation=node.node.kind)
        return self._call_workflow_model(
            context, work, execution, payload, revalidate,
        )

    def _call_workflow_model(
        self, context: TrustedExecutionContext, work: ModelWork, execution: WorkflowModelExecution,
        payload: JsonValue, revalidate: Callable[[Connection], bool | None], *,
        iteration: int | None = None,
        prepare_input: Callable[[Connection], tuple[JsonValue, TextCapacityLimits]] | None = None,
        read_guard: Callable[[Connection], bool | None] | None = None,
    ) -> tuple[ModelCallView, AgentModelOutput | None] | None:
        gateway = self.model_gateway
        assert gateway is not None
        policy = execution.policy
        model = policy.primary_model
        lease = work.lease
        request = WorkflowGatewayRequest(
            selection=ModelSelection(
                manifest_id=execution.manifest_id, node_key=work.node_id, capability="LLM",
                model_id=model.resource_id, revision=model.version,
            ),
            application_id=execution.application_id, purpose=context.purpose,
            invocation_key=workflow_invocation_key(lease.step_id, iteration),
            max_output_tokens=policy.max_output_tokens, input=payload,
            budget_scope_id=execution.budget_scope_id, currency="CNY",
            reservation_amount=Decimal(policy.max_cost_cny),
            timeout_seconds=max(1, min(
                policy.timeout_seconds,
                int((execution.deadline_at - datetime.now(UTC)).total_seconds()),
            )),
            attribution=execution.attribution,
        )
        inherited = gateway.read_continued_workflow_output(
            context, lease, request, revalidate=read_guard or revalidate,
            iteration=iteration, prepare_input=prepare_input,
        )
        if inherited is not None:
            return inherited
        invocation = gateway.invoke_workflow(
            context, lease, request, revalidate=revalidate, prepare_input=prepare_input,
        )
        if invocation is None:
            return None
        call = invocation.call
        output = gateway.read_agent_output(
            context, lease, request, call.call_id, revalidate=read_guard or revalidate,
        ) if (
            call.send_state is ModelCallSendState.Sent
        ) else None
        return call, output

    def _invoke_planner(
        self, context: TrustedExecutionContext, work: ModelWork, execution: WorkflowModelExecution,
        planner: WorkflowPlanner, revalidate: Callable[[Connection], bool | None],
        trace: AgentTrace,
    ) -> tuple[ModelCallView, AgentModelOutput | None] | None:
        resolver = self.workflow_skills
        if resolver is None:
            raise ValueError("当前环境缺少 Skill 服务")
        bindings = {item.skill.asset_id: item for item in execution.agent_skills[work.node_id]}
        trace.skill_revisions = tuple(item.skill.revision_id for item in bindings.values())
        outputs: list[JsonValue] = []
        pending_steps: list[WorkflowPlanStep] = []

        def read_guard(connection: Connection) -> bool:
            if revalidate(connection) is False:
                return False
            for binding in bindings.values():
                resolver.load_workflow(connection, context, binding)
            return True

        def prepare_input(
            connection: Connection, *, selected: tuple[UUID, ...], payload: dict[str, JsonValue],
        ) -> tuple[JsonValue, TextCapacityLimits]:
            profiles: list[ContextProfileDefinition] = []
            evidence: list[JsonValue] = []
            for skill_id, binding in bindings.items():
                resolved = resolver.load_workflow(connection, context, binding)
                profiles.append(resolved.context_profile)
                if skill_id in selected:
                    evidence.append({
                        "skill_id": str(skill_id),
                        "asset_revision_id": str(binding.skill.revision_id),
                        "path": resolved.instruction.path,
                        "checksum": resolved.instruction.checksum,
                        "content": resolved.instruction.content,
                    })
            max_context = min(item.max_context_tokens for item in profiles)
            capacity = TextCapacityLimits(
                input_tokens=max_context, context_tokens=max_context,
                output_tokens=min(item.output_reserved_tokens for item in profiles),
            )
            return {**payload, "skills": evidence}, capacity

        for iteration in range(1, planner.maximum_iterations + 1):
            step = pending_steps.pop(0) if pending_steps else None
            payload: dict[str, JsonValue] = {
                "agent_strategy": "规划与执行", "task": work.prompts["task"],
                "iteration": iteration, "maximum_iterations": planner.maximum_iterations,
            }
            if step is None:
                payload.update(phase="plan", output_schema=AGENT_PLAN_SCHEMA)
                selected = tuple(bindings)
            else:
                payload.update(
                    phase="execute", step=step.model_dump(mode="json"), previous_results=[*outputs],
                    output_schema=WorkflowAgentAnswer.model_json_schema(),
                )
                selected = (step.skill_id,)

            result = self._call_workflow_model(
                context, work, execution, payload, revalidate, iteration=iteration,
                prepare_input=partial(prepare_input, selected=selected, payload=payload),
                read_guard=read_guard,
            )
            if result is None:
                return None
            call, output = result
            trace.call_ids.append(str(call.call_id))
            if output is None:
                return result
            if step is None:
                if not agent_plan_validator.is_valid(output.output):
                    trace.issue = "agent_plan_invalid"
                    return call, None
                proposal = WorkflowPlanProposal.model_validate(output.output)
                if len(proposal.steps) >= planner.maximum_iterations:
                    trace.issue = "agent_iteration_limit"
                    return call, None
                if any(item.skill_id not in bindings for item in proposal.steps):
                    trace.issue = "agent_plan_invalid"
                    return call, None
                pending_steps.extend(proposal.steps)
                continue
            if not agent_decision_validator.is_valid(output.output):
                trace.issue = "agent_decision_invalid"
                return call, None
            decision = agent_decision.validate_python(output.output)
            if not isinstance(decision, WorkflowAgentAnswer):
                trace.issue = "agent_decision_invalid"
                return call, None
            if not pending_steps:
                return call, output.model_copy(update={"output": decision.output})
            outputs.append(decision.output)
        raise ValueError("Agent V2 缺少终止结果")

    def _invoke_agent(
        self, context: TrustedExecutionContext, work: ModelWork, execution: WorkflowModelExecution,
        agent: WorkflowAgent, revalidate: Callable[[Connection], bool | None], trace: AgentTrace,
    ) -> tuple[ModelCallView, AgentModelOutput | None] | None:
        tools = self.workflow_tools
        if tools is None:
            raise ValueError("当前环境缺少工具服务")
        publication = execution.agent_tools[work.node_id]
        definitions: list[JsonValue] = []
        for identifier in publication.tool_ids:
            definition = tools.registry.resolve(publication, identifier)
            definitions.append({
                "tool_id": definition.tool_id,
                "arguments": tools.registry.schemas.definition_schema(definition.input_schema),
            })
        blocked = False

        def read_guard(connection: Connection) -> bool:
            nonlocal blocked
            if revalidate(connection) is False:
                return False
            blocked = not tools.sources_current(connection, context, trace.sources, work.inputs)
            return not blocked

        previous_call: ModelCallView | None = None
        for iteration in range(1, agent.maximum_iterations + 1):
            result = self._call_workflow_model(context, work, execution, {
                "agent_strategy": "Function Calling", "instruction": work.prompts["instruction"],
                "task": work.inputs, "tools": definitions, "observations": [*trace.observations],
                "iteration": iteration, "maximum_iterations": agent.maximum_iterations,
                "output_schema": AGENT_DECISION_SCHEMA,
            }, read_guard, iteration=iteration)
            if blocked and previous_call is not None:
                trace.issue = "agent_tool_denied"
                return previous_call, None
            if result is None:
                return None
            call, output = result
            previous_call = call
            trace.call_ids.append(str(call.call_id))
            if output is None:
                return result
            if not agent_decision_validator.is_valid(output.output):
                trace.issue = "agent_decision_invalid"
                return call, None
            decision = agent_decision.validate_python(output.output)
            if isinstance(decision, WorkflowAgentAnswer):
                return call, output.model_copy(update={"output": decision.output})
            if iteration == agent.maximum_iterations:
                trace.issue = "agent_iteration_limit"
                return call, None
            tool = tools.definition(publication, decision)
            if tool is None or any(decision == original for _, original in trace.sources):
                trace.issue = "agent_tool_invalid"
                return call, None
            with self.runtime.engine.begin() as connection:
                if not RuntimeQueue(self.runtime.engine).has_current(
                    connection, work.lease,
                ) or revalidate(connection) is False:
                    return None
                actor = tools.authority(connection, context, tool, decision, work.inputs)
                if actor is None:
                    trace.issue = "agent_tool_denied"
                    return call, None
                trace.observations.append(tools.observe(
                    connection, work.lease, actor, tool, decision, call.call_id, iteration,
                ))
            trace.sources.append((tool, decision))
        raise ValueError("Agent 缺少终止结果")

    def _commit_model(
        self, connection: Connection, scope: RunScope, work: ModelWork,
        report: SchemaDebugReport, plan: WorkflowDebugPlan, request_id: UUID,
        result: tuple[ModelCallView, AgentModelOutput | None],
        agent_trace: AgentTrace | None = None,
    ) -> bool:
        run = self.runtime.stream.locked_run(connection, scope)
        if run["status"] in TERMINAL_STATES or not RuntimeQueue(self.runtime.engine).has_current(
            connection, work.lease,
        ):
            return False
        lease = work.lease
        self.runtime.verify_lease_in_transaction(connection, lease, lease.run_version)
        workflow = report.workflow
        assert workflow is not None
        trace = {step.node_id: step for step in workflow.steps}
        step = trace[work.node_id]
        step.elapsed_ms = (monotonic_ns() - work.started) // 1_000_000
        call, output = result
        if output is None:
            unknown = call.send_state is ModelCallSendState.SendUnknown
            keyword = "model_send_unknown" if unknown else (
                agent_trace.issue if agent_trace and agent_trace.issue else "model_output"
            )
            report.issues = [SchemaDebugIssue(path=[work.node_id], keyword=keyword)]
            workflow.failed_at = "node"
            step.state = "Failed"
            step.output = {"call_id": str(call.call_id), "send_state": call.send_state.value}
            if agent_trace is not None:
                step.output.update(self._agent_evidence(agent_trace))
            step.result_ref = uuid5(scope.run_id, SCHEMA_DEBUG_NODE)
            self._finish_trace(connection, scope, plan, workflow, trace, failed=True)
            self._commit_report(connection, scope, lease, report, request_id, error=ErrorEnvelope(
                code=("DEBUG_WORKFLOW_MODEL_SEND_UNKNOWN" if unknown else
                      "DEBUG_WORKFLOW_AGENT_FAILED" if agent_trace else
                      "DEBUG_WORKFLOW_MODEL_FAILED"),
                request_id=request_id, message={
                    "agent_decision_invalid": "Agent 提案未通过格式校验",
                    "agent_iteration_limit": "Agent 已达到配置的迭代次数",
                    "agent_tool_invalid": "Agent 的工具提案未通过清单、参数或重复检查",
                    "agent_tool_denied": "Agent 缺少工具目标或原观察结果的当前读取权限",
                }.get(keyword, "模型原调用未取得可用的完成回执"),
                recovery_action=(RecoveryAction.RECONCILE_ORIGINAL if unknown
                                 else RecoveryAction.READ_CURRENT),
                retryable=False, related_refs=[str(call.call_id)],
            ))
            return False
        variables: dict[str, JsonValue] = {
            "output": output.output, "call_id": str(output.call_id),
            "response_ref": str(output.response_ref), "evidence_ref": str(output.evidence_ref),
        }
        if isinstance(output.output, str):
            variables["text"] = output.output
        elif isinstance(output.output, dict) and isinstance(output.output.get("text"), str):
            variables["text"] = output.output["text"]
        if agent_trace is not None:
            variables.update(self._agent_evidence(agent_trace))
        node = plan.nodes[work.node_id]
        issues: list[SchemaDebugIssue] = []
        if node.model_output_schema is not None:
            validator = cast(Validator, Draft202012Validator(
                node.model_output_schema, registry=Registry(),
                format_checker=Draft202012Validator.FORMAT_CHECKER,
            ))
            issues = [SchemaDebugIssue(
                path=[work.node_id, "output", *(str(part) for part in issue.absolute_path)],
                keyword=str(issue.validator),
            ) for issue in islice(validator.iter_errors(output.output), 51)]
        elif (
            agent_trace is None and node.node.configuration.get("输出格式") in (None, "", "文本")
            and "text" not in variables
        ):
            issues = [SchemaDebugIssue(path=[work.node_id, "output"], keyword="type")]
        if issues:
            report.issues, report.truncated = issues[:50], len(issues) > 50
            workflow.failed_at = "node"
            step.state, step.output = "Failed", variables
            step.result_ref = uuid5(scope.run_id, SCHEMA_DEBUG_NODE)
            self._finish_trace(connection, scope, plan, workflow, trace, failed=True)
            self._commit_report(connection, scope, lease, report, request_id, error=ErrorEnvelope(
                code="DEBUG_WORKFLOW_MODEL_OUTPUT_INVALID", request_id=request_id,
                message="模型原输出未通过节点格式检查", recovery_action=RecoveryAction.REVISE_INPUT,
                retryable=False, related_refs=[str(call.call_id)],
            ))
            return False
        if node.node.kind == "question-classifier":
            assert isinstance(output.output, dict) and isinstance(output.output["category"], str)
            category = output.output["category"]
            variables.update(category=category, branch=category)
        ref = uuid5(scope.run_id, f"workflow-node/{work.node_id}")
        self.runtime.results.save(
            connection, scope, result_ref=ref, resource_type="step_output",
            object_id=lease.step_id, version=lease.step_version + 1,
            schema_id=WORKFLOW_DEBUG_OUTPUT, schema_version="1.0.0",
            content={"input": work.inputs, "variables": variables},
        )
        self.runtime.commit_step_in_transaction(connection, lease, ref, lease.run_version)
        step.state, step.result_ref = "Succeeded", ref
        step.input = None
        return True

    def _commit_tool(
        self, connection: Connection, scope: RunScope, work: ToolWork,
        report: SchemaDebugReport, plan: WorkflowDebugPlan, request_id: UUID,
        result: WorkflowToolCallResult,
    ) -> bool:
        run = self.runtime.stream.locked_run(connection, scope)
        if run["status"] in TERMINAL_STATES or not RuntimeQueue(self.runtime.engine).has_current(
            connection, work.lease,
        ):
            return False
        lease = work.lease
        self.runtime.verify_lease_in_transaction(connection, lease, lease.run_version)
        workflow = report.workflow
        assert workflow is not None
        trace = {step.node_id: step for step in workflow.steps}
        step = trace[work.node_id]
        step.elapsed_ms = (monotonic_ns() - work.started) // 1_000_000
        if result.is_error:
            report.issues = [SchemaDebugIssue(path=[work.node_id], keyword="tool_call_failed")]
            workflow.failed_at = "node"
            step.state = "Failed"
            step.output = {
                "tool_id": result.tool_id,
                "call_id": str(result.call_id),
                "outcome": result.outcome,
                "http_status": result.http_status,
                "output": result.response,
            }
            step.result_ref = uuid5(scope.run_id, SCHEMA_DEBUG_NODE)
            self._finish_trace(connection, scope, plan, workflow, trace, failed=True)
            self._commit_report(connection, scope, lease, report, request_id, error=ErrorEnvelope(
                code="DEBUG_WORKFLOW_TOOL_FAILED", request_id=request_id,
                message="工具调用未返回成功结果", recovery_action=RecoveryAction.READ_CURRENT,
                retryable=False, related_refs=[str(result.call_id)],
            ))
            return False
        variables: dict[str, JsonValue] = {
            "tool_id": result.tool_id,
            "call_id": str(result.call_id),
            "outcome": result.outcome,
            "http_status": result.http_status,
            "duration_ms": result.duration_ms,
            "output": result.response,
            "text": json.dumps(result.response, ensure_ascii=False),
        }
        ref = uuid5(scope.run_id, f"workflow-node/{work.node_id}")
        self.runtime.results.save(
            connection, scope, result_ref=ref, resource_type="step_output",
            object_id=lease.step_id, version=lease.step_version + 1,
            schema_id=WORKFLOW_DEBUG_OUTPUT, schema_version="1.0.0",
            content={"input": {"arguments": work.arguments, **work.inputs}, "variables": variables},
        )
        self.runtime.commit_step_in_transaction(connection, lease, ref, lease.run_version)
        step.state, step.result_ref = "Succeeded", ref
        step.input = None
        return True

    @staticmethod
    def _agent_evidence(trace: AgentTrace) -> dict[str, JsonValue]:
        evidence: dict[str, JsonValue] = {"call_ids": [*trace.call_ids], "tools": [
            {"tool_id": item["tool_id"], "result_ref": item["result_ref"]}
            for item in trace.observations
        ]}
        if trace.skill_revisions:
            evidence["skill_revisions"] = [str(item) for item in trace.skill_revisions]
        return evidence

    def _claim_workflow(
        self, connection: Connection, scope: RunScope, has_review: bool, lease_seconds: int,
        *, queue: str = SCHEMA_DEBUG_QUEUE,
    ) -> JobLease:
        if not has_review or queue == PUBLISHED_WORKFLOW_QUEUE:
            return self._claim(connection, scope, lease_seconds, queue=queue)
        for queue in (SCHEMA_DEBUG_QUEUE, SCHEMA_DEBUG_REVIEW_QUEUE):
            lease = self.runtime.claim_step(
                scope, queue, uuid5(scope.environment_id, queue), lease_seconds,
                connection=connection,
            )
            if lease is not None:
                return lease
        raise ValueError("当前工作流没有可领取的调试步骤")

    @staticmethod
    def _review_report_ref(wait_id: UUID) -> UUID:
        return uuid5(wait_id, "workflow-review-report")

    def _wait_for_review(
        self, connection: Connection, scope: RunScope, lease: JobLease,
        plan: WorkflowDebugPlan, report: SchemaDebugReport, result: WorkflowDebugResult,
        trace: dict[str, WorkflowDebugStep], inputs: dict[str, Any], prompt: str,
        review: WorkflowReview, deadline_at: datetime, elapsed_ms: int,
    ) -> None:
        if plan.review_node_id is None:
            raise ValueError("工作流缺少确认节点")
        wait_id = uuid5(lease.step_id, "workflow-debug-review")
        digest = parameter_digest({
            "run_id": str(scope.run_id), "step_id": str(lease.step_id),
            "workflow_revision": str(plan.revision_ref), "inputs": inputs,
            "recipient": str(review.principal_id), "prompt": prompt,
        })
        expires_at = min(deadline_at, datetime.now(UTC) + timedelta(hours=review.hours))
        wait = WaitResult(
            schema_version="1.0.0", environment_id=scope.environment_id,
            organization_id=scope.organization_id, run_id=scope.run_id, step_id=lease.step_id,
            wait_id=wait_id, version="1", kind=Kind.HUMAN, status=RunWaitStatus.Pending,
            object_id=scope.run_id, object_version=report.application_revision,
            parameter_hash=digest, responsible_principal_id=review.principal_id,
            responsible_role=None, expires_at=expires_at,
            wake_condition_ref="workflow-debug-review",
            question=Question(
                question_type=QuestionType.CONFIRM_ACTION, prompt_text=prompt,
                object_ref=scope.run_id,
                parameter_hash=digest, expires_at=expires_at,
            ),
            answer_schema=None, source_ref=None, decision_ref=None, resolution_ref=None,
            evidence_refs=[],
        )
        report.passed = False
        review_trace = trace[plan.review_node_id]
        review_trace.state = "WaitingHuman"
        review_trace.wait_id = wait_id
        review_trace.elapsed_ms = elapsed_ms
        review_trace.input = inputs
        self._finish_trace(connection, scope, plan, result, trace, failed=False)
        self.runtime.results.save(
            connection, scope, result_ref=self._review_report_ref(wait_id),
            resource_type="step_output", object_id=lease.step_id, version=lease.step_version + 1,
            schema_id=SCHEMA_DEBUG_REPORT, schema_version="1.0.0",
            content=report.model_dump(mode="json", exclude_unset=True),
        )
        self.runtime.persist_waits_in_transaction(connection, lease, (wait,), lease.run_version)

    def resume_review(
        self, connection: Connection, scope: RunScope, run: dict[str, Any], wait: WaitResult,
        request_id: UUID, model_identity: WorkflowModelIdentity | None,
        *, trigger_event: TriggerRunEvent | None = None,
    ) -> WorkflowModelContinuation | None:
        if (
            wait.status is not RunWaitStatus.Resolved
            or wait.wake_condition_ref != "workflow-debug-review"
        ):
            raise PermissionError("当前工作流需要原确认决定")
        proof, plan = self.fixed_workflow(run)
        if proof.graph.application_revision != wait.object_version:
            raise PermissionError("原等待与固定应用修订不一致")
        receipt = self.runtime.results.read(
            connection, scope, self._review_report_ref(wait.wait_id),
        )
        report = SchemaDebugReport.model_validate(receipt.content)
        if report.input_schema_checksum != proof.input_asset.checksum:
            raise PermissionError("输入 Schema 与原调试回执不一致")
        execution = None
        if plan.model_node_ids:
            execution = self._fixed_model_execution(scope, run, proof, model_identity)
        variables = trigger_workflow_variables(run["input"]["variables"], trigger_event)
        work = self._execute_workflow(
            connection, scope, run["version"], variables, report, request_id,
            plan, proof.input_asset, proof.output_asset, run["deadline_at"], cleared_wait=wait,
            lease_seconds=execution.lease_seconds if execution else 30,
            queue=PUBLISHED_WORKFLOW_QUEUE if "published_workflow" in run["admission"]
            else SCHEMA_DEBUG_QUEUE,
        )
        if work is None:
            return None
        if execution is None:
            raise PermissionError("人工确认后的模型节点缺少固定的推理策略")
        return WorkflowModelContinuation(
            work, execution, plan, report, variables, proof.input_asset, proof.output_asset,
        )

    @staticmethod
    def fixed_workflow(run: dict[str, Any]) -> tuple[WorkflowResumeProof, WorkflowDebugPlan]:
        admission = run["admission"]
        debug = (admission.get("schema_debug") or admission.get("evaluation_sample")
                 or admission["published_workflow"])
        metadata = debug["workflow"]
        if "resume" not in metadata:
            raise PermissionError("原调试缺少固定的工作流恢复依据")
        proof = WorkflowResumeProof.model_validate(metadata["resume"])
        shared = metadata["shared_content_ref"]
        plan = WorkflowDebugPlan.compile(proof.graph, UUID(shared) if shared else None)
        if (
            (plan.revision_ref, plan.checksum)
            != (UUID(metadata["revision_ref"]), metadata["checksum"])
            or proof.graph.application_id != run["application_id"]
            or proof.graph.application_revision != debug["application_revision"]
            or proof.input_asset.content_id != UUID(metadata["input_schema_ref"])
            or ("input_schema_checksum" in metadata
                and proof.input_asset.checksum != metadata["input_schema_checksum"])
            or proof.output_asset.content_id != UUID(metadata["output_schema_ref"])
            or proof.output_asset.checksum != metadata["output_schema_checksum"]
        ):
            raise PermissionError("当前工作流恢复来源与原登记不一致")
        return proof, plan

    @staticmethod
    def store_workflow_identity(
        connection: Connection, scope: RunScope, origin: WorkflowModelIdentity,
    ) -> None:
        connection.execute(text("""
            INSERT INTO runtime.workflow_model_identity
                (environment_id,organization_id,run_id,document)
            VALUES(:environment_id,:organization_id,:run_id,:document)
        """).bindparams(bindparam("document", type_=JSONB)), {
            **scope.parameters(), "document": origin.model_dump(mode="json"),
        })

    def _fixed_model_execution(
        self, scope: RunScope, run: dict[str, Any], proof: WorkflowResumeProof,
        binding: WorkflowModelIdentity | None,
    ) -> WorkflowModelExecution:
        metadata = run["admission"]["schema_debug"]["workflow"]
        original = next((item for item in proof.authorities if item.action == "model.call"), None)
        if original is None:
            raise PermissionError("原调试缺少固化的模型授权和费用归属")
        return WorkflowModelExecution(
            run["application_id"],
            ApplicationInferencePolicy.model_validate(metadata["model_policy"]),
            UUID(metadata["model_budget_scope_id"]), run["manifest_id"], run["deadline_at"],
            self._model_attribution(scope, proof.graph.application_revision, original, binding),
            proof.agent_tools, proof.agent_skills,
        )

    @staticmethod
    def read_model_identity(
        connection: Connection, scope: RunScope,
    ) -> WorkflowModelIdentity | None:
        document = connection.scalar(text("""
            SELECT document FROM runtime.workflow_model_identity
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND run_id=:run_id
        """), scope.parameters())
        return None if document is None else WorkflowModelIdentity.model_validate(document)

    def _finish_trace(
        self, connection: Connection, scope: RunScope, plan: WorkflowDebugPlan,
        result: WorkflowDebugResult, trace: dict[str, WorkflowDebugStep], *, failed: bool,
    ) -> None:
        steps: dict[str, dict[str, Any]] = {
            row["node_key"]: dict(row) for row in connection.execute(text("""
                SELECT step_id,node_key,status,result_ref FROM runtime.step
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND run_id=:run_id
            """), scope.parameters()).mappings()
        }
        inherited = self.runtime.inherited_workflow_steps(connection, scope)
        original_runs = {step["step_id"]: step["run_id"] for step in inherited.values()}

        @cache
        def read_branch(step_id: UUID, ref: UUID) -> str:
            source = RunScope(scope.environment_id, scope.organization_id,
                              original_runs.get(step_id, scope.run_id))
            branch = self.runtime.read_workflow_branch(connection, source, step_id, ref)
            set_scope(connection, scope)
            return branch

        for key, saved in steps.items():
            if saved["status"] == "Skipped":
                trace[key].state = "Skipped"
                if key in inherited:
                    trace[key].result_ref = inherited[key]["result_ref"]
            elif failed and saved["status"] == "Ready":
                trace[key].state = "Cancelled"
        result.steps = list(trace.values())
        result.edges = [
            WorkflowDebugEdge(
                edge_id=route.edge_id, source_id=route.source_id, target_id=route.target_id,
                label=route.label, state=route.state(
                    inherited.get(route.source_id) or steps.get(route.source_id), read_branch,
                ),
            )
            for route in plan.routes
        ]

    def _read_workflow_output(
        self, connection: Connection, scope: RunScope, ref: UUID,
    ) -> dict[str, Any]:
        output = self.runtime.results.read(connection, scope, ref)
        if str(output.schema_id) != WORKFLOW_DEBUG_OUTPUT:
            raise ValueError("工作流上游结果未使用当前节点输出 Schema")
        return cast(dict[str, Any], output.content)

    def _read_inherited_output(
        self, connection: Connection, scope: RunScope, prior: dict[str, Any],
    ) -> dict[str, Any]:
        original = RunScope(scope.environment_id, scope.organization_id, prior["run_id"])
        ref = prior["result_ref"]
        row = self.runtime.results.row(connection, original, ref)
        if (row["object_id"], row["resource_type"]) != (prior["step_id"], "step_output"):
            raise PermissionError("续接输出与已完成的原步骤不一致")
        saved = self._read_workflow_output(connection, original, ref)
        set_scope(connection, scope)
        return saved

    def _commit_report(
        self, connection: Connection, scope: RunScope, lease: JobLease,
        report: SchemaDebugReport, request_id: UUID, *, error: ErrorEnvelope | None = None,
    ) -> None:
        ref = uuid5(scope.run_id, SCHEMA_DEBUG_NODE)
        self.runtime.results.save(
            connection, scope, result_ref=ref, resource_type="step_output",
            object_id=lease.step_id, version=lease.step_version + 1,
            schema_id=SCHEMA_DEBUG_REPORT, schema_version="1.0.0",
            content=report.model_dump(mode="json", exclude_unset=True),
        )
        if report.passed:
            self.runtime.commit_step_in_transaction(connection, lease, ref, lease.run_version)
        elif error is not None:
            self.runtime.fail_step_in_transaction(connection, lease, lease.run_version, error)
        else:
            stage = report.workflow.failed_at if report.workflow else "input"
            errors = {
                "input": ("DEBUG_INPUT_SCHEMA_INVALID", "输入 JSON 有字段未通过规则校验"),
                "node": ("DEBUG_WORKFLOW_VARIABLE_MISSING", "节点引用的上游变量缺失"),
                "output": ("DEBUG_OUTPUT_SCHEMA_INVALID", "输出变量未通过规则校验"),
            }
            if stage is None:
                raise ValueError("失败的调试缺少错误阶段")
            code, message = errors[stage]
            if stage == "node" and report.issues[0].keyword == "comparison":
                code = "DEBUG_WORKFLOW_COMPARISON_INVALID"
                message = "条件比较需要有效的操作数"
            elif stage == "node" and report.issues[0].keyword == "type":
                code = "DEBUG_WORKFLOW_LIST_INVALID"
                message = "列表输入或字段不符合节点配置"
            elif stage == "node" and report.issues[0].keyword == "prompt":
                code = "DEBUG_WORKFLOW_REVIEW_PROMPT_INVALID"
                message = "人工确认需要有效的提示文字"
            elif stage == "node" and report.issues[0].keyword == "assignment_type":
                code = "DEBUG_WORKFLOW_ASSIGNMENT_TYPE_INVALID"
                message = "赋值结果不符合会话变量类型"
            elif stage == "node" and report.issues[0].keyword == "session_version":
                code = "DEBUG_WORKFLOW_SESSION_VERSION_CONFLICT"
                message = "会话变量已经更新，请重新发起调试"
            self.runtime.fail_step_in_transaction(
                connection, lease, lease.run_version, ErrorEnvelope(
                    code=code, request_id=request_id, message=message,
                    recovery_action=RecoveryAction.REVISE_INPUT, retryable=False,
                    related_refs=[str(ref)],
                ),
            )

    @staticmethod
    def _rows(
        connection: Connection, context: TrustedExecutionContext, *,
        session_id: UUID | None = None, run_id: UUID | None = None, limit: int,
        as_of: datetime | None = None, before_created: datetime | None = None,
        before_run: UUID | None = None,
    ) -> list[RowMapping]:
        scope = RunScope(context.environment_id, context.organization_id, context.resource_id)
        set_scope(connection, scope)
        return list(connection.execute(text("""
            SELECT environment_id,organization_id,run_id,session_id,initiator_id,status,created_at,
                admission->'schema_debug'->'workflow' AS workflow
            FROM runtime.run
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND application_id=:app AND initiator_id=:initiator AND executor_id=:executor
              AND purpose=:purpose AND admission ? 'schema_debug'
              AND (CAST(:session AS uuid) IS NULL OR session_id=:session)
              AND (CAST(:debug_run AS uuid) IS NULL OR run_id=:debug_run)
              AND (CAST(:as_of AS timestamptz) IS NULL OR created_at<=:as_of)
              AND (CAST(:before_created AS timestamptz) IS NULL
                   OR (created_at,run_id)<(:before_created,:before_run))
            ORDER BY created_at DESC, run_id DESC LIMIT :limit
        """), {
            **scope.parameters(), "app": context.resource_id, "initiator": context.initiator_id,
            "executor": context.executor_id, "purpose": context.purpose, "limit": limit,
            "session": session_id, "debug_run": run_id,
            "as_of": as_of, "before_created": before_created, "before_run": before_run,
        }).mappings())

    def _view(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping,
    ) -> SchemaDebugView:
        scope = RunScope(row["environment_id"], row["organization_id"], row["run_id"])
        receipt_ref = uuid5(scope.run_id, SCHEMA_DEBUG_NODE)
        waiting = None
        if row["status"] in {"WaitingHuman", "Rejected", "Cancelled", "Expired"}:
            pending = connection.execute(text("""
                SELECT document FROM runtime.wait WHERE environment_id=:environment_id
                  AND organization_id=:organization_id AND run_id=:run_id AND kind='HUMAN'
                  AND document->>'wake_condition_ref'='workflow-debug-review'
            """), scope.parameters()).scalar_one_or_none()
            if pending is not None:
                waiting = WaitResult.model_validate(pending)
                receipt_ref = self._review_report_ref(waiting.wait_id)
        if row["status"] == "Running" or (
            waiting is None and row["status"] in {"Cancelled", "Expired"}
        ):
            receipt_ref = connection.execute(text("""
                SELECT result_ref FROM runtime.result
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND run_id=:run_id AND schema_id=:schema
                ORDER BY created_at DESC, result_ref DESC LIMIT 1
            """), {**scope.parameters(), "schema": SCHEMA_DEBUG_REPORT}).scalar_one()
        receipt = self.runtime.results.read(connection, scope, receipt_ref)
        view = SchemaDebugView.model_validate({
            **{key: row[key] for key in ("run_id", "session_id", "initiator_id", "created_at")},
            "execution_state": row["status"], "report": receipt.content,
        })
        if view.report.workflow is not None:
            inherited = self.runtime.inherited_workflow_steps(connection, scope)
            for step in view.report.workflow.steps:
                if step.state == "Running" and view.execution_state in {"Cancelled", "Expired"}:
                    step.state = view.execution_state
                    if self.model_gateway is not None and step.node_kind in MODEL_KINDS:
                        original = self.model_gateway.interrupted_workflow_call(
                            context, scope.run_id, step.node_id,
                        )
                        if original is not None:
                            call_id, send_state = original
                            step.output = {"call_id": str(call_id), "send_state": send_state.value}
                if waiting is not None and step.wait_id == waiting.wait_id:
                    if waiting.status is RunWaitStatus.Rejected:
                        step.state = "Rejected"
                    elif waiting.status is RunWaitStatus.Expired:
                        step.state = "Expired"
                    elif waiting.status is RunWaitStatus.Cancelled:
                        step.state = "Cancelled"
                    step.decision_ref = waiting.decision_ref
                if step.result_ref is None or step.result_ref == receipt_ref:
                    continue
                original = inherited.get(step.node_id)
                if original is not None and step.result_ref == original["result_ref"]:
                    output = self._read_inherited_output(connection, scope, original)
                else:
                    output = self._read_workflow_output(connection, scope, step.result_ref)
                if "input" in output:
                    step.input = output["input"]
                step.output = output["variables"]
        return view

    def history(
        self, context: TrustedExecutionContext, limit: int,
        revalidate: Callable[[Connection], None],
        source_read: DebugSourceRead, *, run_id: UUID | None = None,
        cursors: CursorCodec, cursor: str | None = None,
    ) -> SchemaDebugHistory:
        if context.action != "application.debug":
            raise PermissionError("当前主体没有应用调试权限")
        if cursor is not None and run_id is not None:
            raise AssetFailure(422, "DEBUG_HISTORY_FILTER_CONFLICT", "原运行查询不能携带目录游标")
        digest = parameter_digest({
            "kind": "application_debug_history", "application_id": str(context.resource_id),
            "purpose": context.purpose, "initiator_id": str(context.initiator_id),
            "initiator_policy_version": context.initiator_policy_version,
        })
        page = cursors.decode_page(cursor, context, digest) if cursor is not None else None
        as_of = page.as_of if page is not None else datetime.now(UTC)
        with self.runtime.engine.begin() as connection:
            set_scope(connection, RunScope(
                context.environment_id, context.organization_id, context.resource_id,
            ))
            revalidate(connection)
            rows = self._rows(
                connection, context, limit=limit + 1, run_id=run_id, as_of=as_of,
                before_created=page.created_at if page is not None else None,
                before_run=page.run_id if page is not None else None,
            )
            items: list[SchemaDebugView] = []
            for row in rows[:limit]:
                self._require_sources(connection, row["workflow"], source_read)
                items.append(self._view(connection, context, row))
            next_cursor = None
            if len(rows) > limit:
                last = rows[limit - 1]
                next_cursor = cursors.page(
                    context, digest, last["created_at"], last["run_id"], as_of,
                )
            return SchemaDebugHistory(items=items, next_cursor=next_cursor)

    @staticmethod
    def _require_sources(
        connection: Connection, workflow: dict[str, Any] | None, source_read: DebugSourceRead,
    ) -> None:
        if workflow is None:
            return
        for field in ("input_schema_ref", "output_schema_ref", "shared_content_ref"):
            if workflow[field] is not None:
                source_read(connection, UUID(workflow[field]), "asset_content.read")
        if workflow["shared_content_ref"] is not None:
            source_read(connection, UUID(workflow["revision_ref"]), "asset_revision.read")

    def project_counts(
        self, context: TrustedExecutionContext, applications: dict[UUID, UUID], as_of: datetime,
    ) -> dict[UUID, int]:
        if (context.resource_id, context.action) != (context.organization_id, "project.read"):
            raise PermissionError("调试汇总需要当前项目目录权限")
        counts = dict.fromkeys(applications.values(), 0)
        if not applications:
            return counts
        scope = RunScope(context.environment_id, context.organization_id, context.resource_id)
        with self.runtime.engine.begin() as connection:
            set_scope(connection, scope)
            for row in connection.execute(text("""
                SELECT application_id,admission->>'project_id' AS project_id,count(*) AS run_count
                FROM runtime.run
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND application_id=ANY(:applications) AND created_at<=:as_of
                  AND initiator_id=:initiator AND executor_id=:executor
                  AND purpose=:purpose AND admission ? 'schema_debug'
                GROUP BY application_id,admission->>'project_id'
            """), {
                **scope.parameters(), "applications": list(applications), "as_of": as_of,
                "initiator": context.initiator_id, "executor": context.executor_id,
                "purpose": context.purpose,
            }):
                project_id = applications[row.application_id]
                if row.project_id == str(project_id):
                    counts[project_id] += row.run_count
        return counts

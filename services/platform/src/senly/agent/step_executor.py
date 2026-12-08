from dataclasses import dataclass
from uuid import UUID, uuid5

from senly.agent.context_builder import ContextBuilder
from senly.agent.ontology_tools import (
    ONTOLOGY_TOOLS,
    ActionProposalIntent,
    OntologyToolRequest,
    read_ontology,
    read_resource,
)
from senly.agent.tool_registry import AgentToolPublication
from senly.contracts.governance_upgrade_models import HookMountPoint, StageOntologyActionInput
from senly.contracts.metering_models import ModelCallSendState, ModelCallView
from senly.contracts.models import ErrorEnvelope, RecoveryAction, RunView
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.cp01 import AgentGatewayRequest, ModelGateway
from senly.ontology.proposals import stage_proposal
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope
from senly.runtime.service import RunService

AGENT_STEP_OUTPUT = "urn:senly:lld:runtime:1.0.0#/$defs/AgentStepOutput"


@dataclass(frozen=True)
class AgentStepExecution:
    run: RunView
    call: ModelCallView | None
    result_ref: UUID | None


class AgentStepExecutor:
    def __init__(self, runs: RunService, gateway: ModelGateway, builder: ContextBuilder) -> None:
        runs.results.registry.require_schema_references((AGENT_STEP_OUTPUT,))
        runs.results.schema_versions[AGENT_STEP_OUTPUT] = "1.0.0"
        builder.results.registry.require_schema_references((AGENT_STEP_OUTPUT,))
        builder.results.schema_versions[AGENT_STEP_OUTPUT] = "1.0.0"
        self.runs = runs
        self.gateway = gateway
        self.builder = builder

    def execute(
        self, context: TrustedExecutionContext, lease: JobLease,
        request: AgentGatewayRequest, *, request_id: UUID,
    ) -> AgentStepExecution:
        if self.runs.harness is not None:
            with self.runs.engine.begin() as connection:
                lease, blocked = self.runs.guard_harness_step(
                    connection, context, lease, HookMountPoint.BeforeModelSend,
                    {"session": {"valid": True}},
                )
                if blocked is not None:
                    return AgentStepExecution(blocked, None, None)
        # CP01 在独立事务中登记发送与回执，调用供应商时释放数据库事务。
        invocation = self.gateway.invoke_agent(
            context, lease, request, self.builder, report_unknown=True,
        )
        call = invocation.call
        if call.send_state not in {
            ModelCallSendState.Sent, ModelCallSendState.NotSent, ModelCallSendState.SendUnknown,
        }:
            raise ValueError("模型原调用尚无可提交的发送状态")
        if call.send_state is not ModelCallSendState.Sent:
            unknown = call.send_state is ModelCallSendState.SendUnknown
            run = self.runs.fail_step(
                lease, lease.run_version, ErrorEnvelope(
                    code="AGENT_MODEL_SEND_UNKNOWN" if unknown else "AGENT_MODEL_NOT_SENT",
                    request_id=request_id,
                    message="模型原请求发送结果未知" if unknown else "模型服务确认原请求未发送",
                    recovery_action=(RecoveryAction.RECONCILE_ORIGINAL if unknown
                                     else RecoveryAction.READ_CURRENT),
                    retryable=False, related_refs=[str(call.call_id)],
                ),
            )
            return AgentStepExecution(run, call, None)

        output = self.gateway.read_agent_output(context, lease, request, call.call_id)
        if output is None:
            run = self.runs.fail_step(
                lease, lease.run_version, ErrorEnvelope(
                    code="AGENT_MODEL_OUTPUT_UNAVAILABLE", request_id=request_id,
                    message="模型原调用缺少可供当前节点使用的完成回执",
                    recovery_action=RecoveryAction.READ_CURRENT, retryable=False,
                    related_refs=[str(call.call_id)],
                ),
            )
            return AgentStepExecution(run, call, None)
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        result_ref = uuid5(lease.step_id, f"agent-model-output/{output.call_id}")
        with self.runs.engine.begin() as connection:
            self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
            run_row = self.builder._locked_run_step(connection, context, lease, request.selection)
            node = next(item for item in run_row.admission["nodes"]
                        if item["node_key"] == run_row.node_key)
            if node.get("ontology_planning"):
                intent = ActionProposalIntent.model_validate(output.output)
                output = output.model_copy(update={"output": intent.model_dump(mode="json")})
            tool_id = output.output.get("tool_id") if isinstance(output.output, dict) else None
            if isinstance(tool_id, str) and tool_id in ONTOLOGY_TOOLS:
                invocation = OntologyToolRequest.model_validate(output.output)
                publication = AgentToolPublication.model_validate(node["agent_tools"])
                tool = self.builder.tools.resolve(publication, invocation.tool_id)
                self.builder.tools.validate_input(tool, invocation.arguments)
                self.runs.check_plugin_run(context, scope, connection=connection)
                lease, blocked = self.runs.guard_harness_step(
                    connection, context, lease, HookMountPoint.PreToolUse,
                    {
                        "tool": {"name": tool_id, "side_effect": tool.side_effect},
                        "params": invocation.arguments,
                        "approval": {"valid": False},
                        "schema": {"valid": True},
                    },
                )
                if blocked is not None:
                    return AgentStepExecution(blocked, call, None)
                if invocation.tool_id == "stage_ontology_action":
                    intent = StageOntologyActionInput.model_validate(invocation.arguments)
                    stage_context = self.builder._access(
                        connection, context, intent.target_object_id, tool.permission,
                    )
                    stage_proposal(connection, self.runs, stage_context, lease, intent)
                    run = self.runs.stream.snapshot(connection, scope).run
                    return AgentStepExecution(run, call, None)
                resource = read_resource(
                    invocation.tool_id, invocation.arguments, run_row.application_id,
                )
                read_access = self.builder._access(connection, context, resource, tool.permission)
                read_ontology(connection, read_access, invocation.tool_id, invocation.arguments)
                lease, blocked = self.runs.guard_harness_step(
                    connection, context, lease, HookMountPoint.PostToolUse,
                    {"tool": {"name": tool_id}, "schema": {"valid": True}},
                )
                if blocked is not None:
                    return AgentStepExecution(blocked, call, None)
                output = output.model_copy(update={"output": {
                    "ontology_observation": invocation.model_dump(mode="json"),
                }})
            lease, blocked = self.runs.guard_harness_step(
                connection, context, lease, HookMountPoint.BeforeAdoption,
                {"schema": {"valid": True}},
            )
            if blocked is not None:
                return AgentStepExecution(blocked, call, None)
            self.runs.results.save(
                connection, scope, result_ref=result_ref, resource_type="step_output",
                object_id=lease.step_id, version=lease.step_version + 1,
                schema_id=AGENT_STEP_OUTPUT, schema_version="1.0.0",
                content=output.model_dump(mode="json"),
            )
            run = self.runs.commit_step_in_transaction(
                connection, lease, result_ref, lease.run_version,
            )
        return AgentStepExecution(run, call, result_ref)

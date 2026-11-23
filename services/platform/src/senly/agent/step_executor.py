from dataclasses import dataclass
from uuid import UUID, uuid5

from senly.agent.context_builder import ContextBuilder
from senly.contracts.metering_models import ModelCallSendState, ModelCallView
from senly.contracts.models import ErrorEnvelope, RecoveryAction, RunView
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.cp01 import AgentGatewayRequest, ModelGateway
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope
from senly.runtime.service import RunService

AGENT_STEP_OUTPUT = "urn:senly:lld:runtime:1.0.0#/$defs/AgentStepOutput"


@dataclass(frozen=True)
class AgentStepExecution:
    run: RunView
    call: ModelCallView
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

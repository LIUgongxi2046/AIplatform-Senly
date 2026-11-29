from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Protocol, cast
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.agent.context_builder import ContextBuilder
from senly.content.run_originals import PreparedRunOriginal
from senly.contracts.capability_models import (
    ModelActiveConfiguration,
    ModelConfiguration,
    ModelStatus,
    ModelVerificationInput,
    ModelVerificationProfileDefinition,
)
from senly.contracts.catalog_models import ApplicationInferencePolicy
from senly.contracts.metering_models import (
    MeteringUsageCategory,
    MeteringUsageRole,
    MeteringUsageState,
    ModelCallConfiguration,
    ModelCallSendState,
    ModelCallView,
)
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.identity.secrets import SecretProvider
from senly.metering.budget import Amount
from senly.metering.models import (
    CallPreparation,
    HistoricalAttribution,
    NativeMeasurement,
    PriceDefinition,
    UsageEvidence,
)
from senly.metering.queries import MeteringQueries
from senly.metering.store import MeteringStore
from senly.model_gateway.access import ModelAccessService
from senly.model_gateway.bindings import BoundModel, ModelBindings, ModelSelection
from senly.model_gateway.credential import CredentialRotationService
from senly.model_gateway.errors import (
    ModelInputError,
    ModelSendUnknown,
    ModelUnavailable,
    ModelVersionConflict,
)
from senly.model_gateway.provider import (
    ProviderEndpoint,
    ProviderInvocation,
    ProviderReply,
    ProviderTransport,
)
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.tokenizer import (
    PreparedTokenizer,
    TextCapacityLimits,
    serialize_model_input,
)
from senly.runtime.lifecycle import TERMINAL_STATES
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope

WORKFLOW_CALL_KEY = """
    (c.invocation_key='workflow-debug-model/' || c.step_id::text
     OR c.invocation_key ~ ('^workflow-debug-agent/' || c.step_id::text || '/[1-9][0-9]*$'))
"""


def workflow_invocation_key(step_id: UUID, iteration: int | None = None) -> str:
    if iteration is None:
        return f"workflow-debug-model/{step_id}"
    if iteration < 1:
        raise ValueError("Agent 轮次必须为正整数")
    return f"workflow-debug-agent/{step_id}/{iteration}"


class CallParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    selection: ModelSelection
    application_id: UUID
    purpose: str
    invocation_key: Annotated[str, Field(min_length=1, max_length=128)]
    max_output_tokens: Annotated[int, Field(ge=0)]
    budget_scope_id: UUID
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    reservation_amount: Amount
    attribution: HistoricalAttribution


class GatewayCall(CallParameters):
    capacity: TextCapacityLimits


class GatewayRequest(GatewayCall):
    input: JsonValue
    serialized_input: Annotated[str, Field(min_length=1)]


class WorkflowGatewayRequest(CallParameters):
    input: JsonValue
    timeout_seconds: Annotated[int, Field(gt=0, le=600)]


class AgentGatewayRequest(GatewayCall):
    skill_id: UUID | None = None
    skill_file_paths: tuple[Annotated[str, Field(min_length=1, max_length=512)], ...] = ()


class GatewayResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call: ModelCallView
    replayed: bool


class AgentModelOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    call_id: UUID
    response_ref: UUID
    evidence_ref: UUID
    provider_request_id: str
    output: JsonValue


class ModelPolicyGuard(Protocol):
    def __call__(
        self, connection: Connection, context: TrustedExecutionContext, model: BoundModel
    ) -> None: ...


class ModelVerificationGuard(Protocol):
    def __call__(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: GatewayRequest,
        verification: ModelVerificationInput,
        bound: BoundModel,
    ) -> None: ...


class ModelGateway:
    def __init__(
        self,
        engine: Engine,
        registry: ModelRegistry,
        bindings: ModelBindings,
        meter: MeteringStore | None = None,
        access: ModelAccessService | None = None,
        credentials: CredentialRotationService | None = None,
        *,
        authorize: Callable[[Connection, TrustedExecutionContext, UUID, str], None],
        endpoint_for: Callable[[BoundModel], ProviderEndpoint],
        tokenizer_for: Callable[[BoundModel], PreparedTokenizer],
        secrets: SecretProvider,
        policy_guard: ModelPolicyGuard,
        transport_for: Callable[[ProviderEndpoint], ProviderTransport],
        queries: MeteringQueries | None = None,
        verification_guard: ModelVerificationGuard | None = None,
    ) -> None:
        self.engine = engine
        self.registry = registry
        self.bindings = bindings
        self.meter = meter or MeteringStore()
        self.access = access
        self.credentials = credentials
        self.authorize = authorize
        self.endpoint_for = endpoint_for
        self.tokenizer_for = tokenizer_for
        self.secrets = secrets
        self.policy_guard = policy_guard
        self.transport_for = transport_for
        self.queries = queries or MeteringQueries(engine)
        self.verification_guard = verification_guard

    def _run_identity(
        self, connection: Connection, lease: JobLease, context: TrustedExecutionContext
    ) -> tuple[UUID, UUID, str | None]:
        row = connection.execute(
            text(
                "SELECT application_id,initiator_id,purpose FROM runtime.run "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND run_id=:run"
            ),
            {
                "environment": lease.environment_id,
                "organization": lease.organization_id,
                "run": lease.run_id,
            },
        ).one()
        if row.initiator_id != context.initiator_id:
            raise PermissionError("模型调用发起主体与原Run不一致")
        return row.application_id, row.initiator_id, row.purpose

    def invoke(
        self,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: GatewayRequest,
        *,
        verification: ModelVerificationInput | None = None,
    ) -> GatewayResult:
        result = self._invoke(context, lease, request, verification, None)
        if result is None:
            raise ModelInputError("原模型调用运行已经终止")
        return result

    def invoke_verification(
        self,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: GatewayRequest,
        verification: ModelVerificationInput,
        prepare: Callable[[Connection], UUID],
    ) -> GatewayResult | None:
        return self._invoke(context, lease, request, verification, prepare)

    def invoke_agent(
        self,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: AgentGatewayRequest,
        builder: ContextBuilder,
        *, report_unknown: bool = False,
    ) -> GatewayResult:
        originals = builder.prepare_originals(self.engine, context, lease, request.selection)
        result = self._invoke(
            context, lease, request, None, None, builder=builder, prepared_originals=originals,
            report_unknown=report_unknown,
        )
        if result is None:
            raise ModelInputError("原模型调用运行已经终止")
        return result

    def invoke_workflow(
        self, context: TrustedExecutionContext, lease: JobLease, request: WorkflowGatewayRequest,
        *, revalidate: Callable[[Connection], bool | None],
        prepare_input: Callable[[Connection], tuple[JsonValue, TextCapacityLimits]] | None = None,
    ) -> GatewayResult | None:
        if self.access is None or self.credentials is None:
            raise ModelInputError("模型工作流缺少调用授权或凭证管理")
        return self._invoke(
            context, lease, request, None, None, report_unknown=True, workflow_guard=revalidate,
            workflow_input=prepare_input,
        )

    def read_agent_output(
        self, context: TrustedExecutionContext, lease: JobLease,
        request: AgentGatewayRequest | WorkflowGatewayRequest, call_id: UUID,
        *, revalidate: Callable[[Connection], bool | None] | None = None,
    ) -> AgentModelOutput | None:
        if (lease.environment_id, lease.organization_id) != (
            context.environment_id, context.organization_id,
        ):
            raise PermissionError("模型原调用超出当前执行范围")
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        selection = request.selection
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, scope.environment_id, scope.organization_id)
            if revalidate is not None and (
                not self.bindings.queue.has_current(connection, lease)
                or revalidate(connection) is False
            ):
                return None
            self.authorize(connection, context, selection.model_id, "model.call")
            call = self.meter.call(connection, scope, call_id)
            if (
                call["step_id"], call["executor_id"], call["invocation_key"],
                call["model_id"], str(call["model_revision"]),
            ) != (
                lease.step_id, context.executor_id, request.invocation_key,
                selection.model_id, selection.revision,
            ):
                raise PermissionError("模型原调用与当前节点、调用标识或模型修订不一致")
            bound = self.bindings.bind(connection, lease, selection)
            application_id, _initiator, purpose = self._run_identity(connection, lease, context)
            if (application_id, purpose) != (request.application_id, request.purpose):
                raise PermissionError("模型原调用与当前应用或用途不一致")
            if self.access is not None:
                self.access.require(
                    connection, context, model_id=selection.model_id,
                    model_revision=int(bound.revision), application_id=application_id,
                    budget_scope_id=request.budget_scope_id, purpose=request.purpose,
                )
            self.policy_guard(connection, context, bound)
            if call["send_state"] != "Sent" or call["provider_request_id"] is None:
                raise ModelInputError("模型原调用尚无确定的已发送回执")
            return self._read_completed_output(
                connection, scope, call_id, bound.definition.model_version,
                call["provider_request_id"],
            )

    @staticmethod
    def _read_completed_output(
        connection: Connection, scope: RunScope, call_id: UUID, model_version: str,
        provider_request_id: str,
    ) -> AgentModelOutput | None:
        response = connection.execute(text("""
                SELECT response_ref,document FROM model_gateway.response
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND call_id=:call_id AND document->>'status'='Completed'
                  AND document->>'provider_request_id'=:provider_request_id
                ORDER BY created_at,response_ref LIMIT 1
        """), {
            **scope.parameters(), "call_id": call_id, "provider_request_id": provider_request_id,
        }).one_or_none()
        if response is None:
            return None
        reply = ProviderReply.model_validate(response.document)
        if (reply.call_id, reply.model_version, reply.provider_request_id) != (
            call_id, model_version, provider_request_id,
        ):
            raise ModelInputError("模型原调用回执与固定模型版本不一致")
        return AgentModelOutput(
            call_id=call_id, response_ref=response.response_ref, evidence_ref=reply.evidence_ref,
            provider_request_id=provider_request_id, output=reply.output,
        )

    def reconcile_original_receipt(
        self,
        call_id: UUID,
        expected_version: str,
        key: str,
        access: Callable[[Connection], tuple[TrustedExecutionContext, ModelCallView]],
        *,
        workflow: bool = False,
    ) -> ModelCallView:
        with self.engine.begin() as connection:
            context, call = access(connection)
            recorded, created = self.registry.begin_command(
                connection, context, "model.original_receipt", key,
                {"call_id": str(call_id), "expected_version": expected_version}, call_id,
            )
            if recorded != call_id:
                raise ModelInputError("查单申请与原调用不一致")
            if not created:
                return call
            if call.version != expected_version:
                raise ModelVersionConflict("原调用版本已变化，请读取当前记录")
            scope = RunScope(context.environment_id, context.organization_id, call.run_id)
            status = connection.execute(
                text(
                    "SELECT status FROM runtime.run WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id"
                ),
                scope.parameters(),
            ).scalar_one()
            if status not in TERMINAL_STATES or call.send_state.value != "SendUnknown":
                raise ModelVersionConflict("仅支持查询已经终止且发送结果未知的原调用")
            if workflow:
                bound, endpoint = self._workflow_receipt_binding(connection, context, scope, call)
            else:
                bound, endpoint = self._original_receipt_binding(connection, scope, call)
            self.policy_guard(connection, context, bound)
            resolved = self.secrets.resolve(
                call.configuration.credential_ref, scope.environment_id,
                endpoint.credential_purpose,
            )
            if (resolved.credential_ref, resolved.version_id) != (
                call.configuration.credential_ref, call.configuration.credential_version,
            ):
                raise PermissionError("原调用登记的供应方凭证版本当前不可用")
            rate_fields = self._rate_fields(connection, context, bound)

        reply = self.transport_for(endpoint).read_original_receipt(
            call_id, bound.definition.model_version, resolved.value,
        )
        with self.engine.begin() as connection:
            access(connection)
            connection.execute(
                text(
                    "SELECT run_id FROM runtime.run WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id FOR UPDATE"
                ),
                scope.parameters(),
            ).scalar_one()
            latest = self.queries.call(context, call_id, connection=connection)
            if latest.version != expected_version or reply.status == "Unknown":
                return latest
            self.policy_guard(connection, context, bound)
            self.registry.record_response(
                connection, scope.environment_id, scope.organization_id, reply,
            )
            current = self.meter.call(connection, scope, call_id)
            self.meter.apply_evidence(
                connection, scope, call_id,
                self._evidence(context, reply, bound, call.currency, rate_fields),
                int(current["usage_version"]),
            )
            return self.queries.call(context, call_id, connection=connection)

    def read_workflow_call(
        self, connection: Connection, context: TrustedExecutionContext, application_id: UUID,
        run_id: UUID, call_id: UUID, model_id: UUID,
    ) -> ModelCallView:
        self.registry.set_scope(connection, context.environment_id, context.organization_id)
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        original = connection.scalar(text(f"""
            SELECT c.call_id FROM metering.model_call c
            JOIN runtime.run r USING(environment_id,organization_id,run_id)
            WHERE c.environment_id=:environment_id AND c.organization_id=:organization_id
              AND c.run_id=:run_id AND c.call_id=:call_id AND c.model_id=:model_id
              AND r.application_id=:application_id AND r.initiator_id=:initiator
              AND r.executor_id=:executor AND c.executor_id=:executor AND r.purpose=:purpose
              AND {WORKFLOW_CALL_KEY}
        """), {
            **scope.parameters(), "call_id": call_id, "model_id": model_id,
            "application_id": application_id, "initiator": context.initiator_id,
            "executor": context.executor_id, "purpose": context.purpose,
        })
        if original is None:
            raise ModelUnavailable("原调试步骤没有对应调用")
        return self.queries.call(context, call_id, connection=connection)

    def interrupted_workflow_call(
        self, context: TrustedExecutionContext, run_id: UUID, node_id: str,
    ) -> tuple[UUID, ModelCallSendState] | None:
        if context.action != "application.debug":
            raise PermissionError("读取原步骤调用标识需要应用调试权限")
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, scope.environment_id, scope.organization_id)
            original = connection.execute(text(f"""
                SELECT c.call_id,c.send_state FROM metering.model_call c
                JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id)
                JOIN runtime.run r USING(environment_id,organization_id,run_id)
                WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
                  AND r.run_id=:run_id AND r.application_id=:application
                  AND r.initiator_id=:initiator AND r.executor_id=:executor AND r.purpose=:purpose
                  AND r.status IN ('Expired','Cancelled') AND s.node_key=:node
                  AND r.admission->'schema_debug'->'workflow'->'model_nodes' ? s.node_key
                  AND c.executor_id=r.executor_id AND c.send_state<>'Prepared'
                  AND {WORKFLOW_CALL_KEY}
                ORDER BY c.created_at DESC,c.call_id DESC LIMIT 1
            """), {
                **scope.parameters(), "application": context.resource_id, "node": node_id,
                "initiator": context.initiator_id, "executor": context.executor_id,
                "purpose": context.purpose,
            }).one_or_none()
            if original is None:
                return None
            return original.call_id, ModelCallSendState(original.send_state)

    def _terminal_workflow_calls(
        self, connection: Connection, context: TrustedExecutionContext, run_id: UUID,
        application_id: UUID, *, include_current: bool, node_key: str | None = None,
    ) -> list[RowMapping]:
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        self.registry.set_scope(connection, scope.environment_id, scope.organization_id)
        return list(connection.execute(text(f"""
                WITH RECURSIVE history(run_id,parent_id,manifest_id) AS (
                    SELECT run_id,resumed_from_run_id,manifest_id FROM runtime.run
                    WHERE environment_id=:environment_id AND organization_id=:organization_id
                      AND run_id=:run_id AND application_id=:application
                      AND initiator_id=:initiator AND executor_id=:executor AND purpose=:purpose
                      AND (:include_current OR resumed_from_run_id IS NOT NULL)
                      AND admission ? 'schema_debug'
                    UNION
                    SELECT p.run_id,p.resumed_from_run_id,p.manifest_id FROM history h
                    JOIN runtime.run p ON p.environment_id=:environment_id
                      AND p.organization_id=:organization_id AND p.run_id=h.parent_id
                      AND p.manifest_id=h.manifest_id
                      AND p.application_id=:application AND p.initiator_id=:initiator
                      AND p.executor_id=:executor AND p.purpose=:purpose
                      AND p.status IN ('Failed','Expired','Cancelled')
                      AND p.admission ? 'schema_debug'
                    JOIN runtime.command command
                      ON (command.environment_id,command.organization_id,command.run_id)
                         =(p.environment_id,p.organization_id,p.run_id)
                      AND command.operation_id='continueRun'
                      AND command.result->>'run_id'=h.run_id::text
                )
                SELECT c.run_id,c.step_id,c.call_id,c.invocation_key,c.send_state,c.model_id,
                       c.model_revision,c.model_version,c.request_hash,c.provider_request_id,
                       CASE WHEN c.invocation_key LIKE 'workflow-debug-agent/%'
                           THEN split_part(c.invocation_key,'/',3)::numeric END AS iteration,
                       EXISTS (SELECT 1 FROM model_gateway.response reply
                           WHERE (reply.environment_id,reply.organization_id,reply.call_id)
                               =(c.environment_id,c.organization_id,c.call_id)
                             AND reply.document->>'status'='Completed'
                             AND reply.document->>'provider_request_id'=c.provider_request_id
                             AND reply.document->>'model_version'=c.model_version) AS completed
                FROM metering.model_call c
                JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id)
                JOIN runtime.run r USING(environment_id,organization_id,run_id)
                JOIN history h ON h.run_id=r.run_id
                WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
                  AND (:include_current OR r.run_id<>:run_id)
                  AND (CAST(:node_key AS text) IS NULL OR s.node_key=:node_key)
                  AND r.status IN ('Failed','Expired','Cancelled') AND s.status<>'Succeeded'
                  AND r.admission->'schema_debug'->'workflow'->'model_nodes' ? s.node_key
                  AND c.executor_id=r.executor_id AND c.send_state NOT IN ('Prepared','NotSent')
                  AND {WORKFLOW_CALL_KEY}
        """), {
            **scope.parameters(), "application": application_id,
            "initiator": context.initiator_id, "executor": context.executor_id,
            "purpose": context.purpose, "include_current": include_current, "node_key": node_key,
        }).mappings())

    @staticmethod
    def _reusable_model_call(row: RowMapping) -> bool:
        return row["send_state"] == "Sent" and row["completed"]

    def has_unresolved_workflow_call(self, context: TrustedExecutionContext, run_id: UUID) -> bool:
        if context.action != "application.debug":
            raise PermissionError("核验原调用需要应用调试权限")
        with self.engine.begin() as connection:
            calls = self._terminal_workflow_calls(
                connection, context, run_id, context.resource_id, include_current=True,
            )
            return any(not self._reusable_model_call(call) for call in calls)

    def read_continued_workflow_output(
        self, context: TrustedExecutionContext, lease: JobLease, request: WorkflowGatewayRequest,
        *, revalidate: Callable[[Connection], bool | None],
        iteration: int | None = None,
        prepare_input: Callable[[Connection], tuple[JsonValue, TextCapacityLimits]] | None = None,
    ) -> tuple[ModelCallView, AgentModelOutput] | None:
        if (lease.environment_id, lease.organization_id) != (
            context.environment_id, context.organization_id,
        ) or request.invocation_key != workflow_invocation_key(lease.step_id, iteration):
            raise PermissionError("读取原模型输出需要匹配当前节点及轮次")
        selection = request.selection
        with self.engine.begin() as connection:
            previous = self._terminal_workflow_calls(
                connection, context, lease.run_id, request.application_id,
                include_current=False, node_key=selection.node_key,
            )
            inherited = [item for item in previous if item["iteration"] == iteration]
            if not inherited:
                if any(iteration is None or item["iteration"] is None
                       or item["iteration"] > iteration for item in previous):
                    raise PermissionError("原模型轮次与当前节点执行顺序不一致")
                return None
            if len(inherited) != 1 or not self._reusable_model_call(inherited[0]):
                raise PermissionError("原模型步骤缺少唯一可消费的确定响应")
            original = inherited[0]
            original_key = workflow_invocation_key(original["step_id"], iteration)
            if original["invocation_key"] != original_key:
                raise PermissionError("原模型调用标识与轮次不一致")
            if (
                not self.bindings.queue.has_current(connection, lease)
                or revalidate(connection) is False
            ):
                raise PermissionError("关联步骤或原资料授权已经变化")
            self.authorize(connection, context, selection.model_id, "model.call")
            self._workflow_admission(connection, lease, request)
            bound = self.bindings.bind(connection, lease, selection)
            application_id, _initiator, purpose = self._run_identity(connection, lease, context)
            if self.access is None or (application_id, purpose) != (
                request.application_id, request.purpose,
            ):
                raise PermissionError("原模型输出的关联应用或用途不一致")
            self.access.require(
                connection, context, model_id=selection.model_id,
                model_revision=int(bound.revision), application_id=application_id,
                budget_scope_id=request.budget_scope_id, purpose=request.purpose,
            )
            self.policy_guard(connection, context, bound)
            payload = prepare_input(connection)[0] if prepare_input is not None else request.input
            expected = parameter_digest({
                "model": str(selection.model_id), "revision": selection.revision,
                "input": serialize_model_input(payload), "output": request.max_output_tokens,
                "invocation": original["invocation_key"],
            })
            if (
                original["model_id"], str(original["model_revision"]),
                original["model_version"], original["request_hash"],
            ) != (selection.model_id, selection.revision, bound.definition.model_version, expected):
                raise PermissionError("关联模型节点的输入或版本与原调用不一致")
            call_id = original["call_id"]
            scope = RunScope(context.environment_id, context.organization_id, original["run_id"])
            call = self.queries.call(context, call_id, connection=connection)
            if call.configuration.configuration_ref != bound.configuration_ref:
                raise PermissionError("关联模型节点的配置与原调用不一致")
            output = self._read_completed_output(
                connection, scope, call_id, original["model_version"],
                original["provider_request_id"],
            )
            if output is None:
                raise ModelInputError("原模型调用缺少已确认的正文")
            self.bindings.queue.renew_in_transaction(
                connection, lease, max(30, request.timeout_seconds + 5),
            )
            return call, output

    def mark_terminal_workflow_call_unknown(
        self, environment_id: UUID, organization_id: UUID,
    ) -> bool:
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, environment_id, organization_id)
            item = connection.execute(text(f"""
                SELECT r.run_id,c.call_id FROM metering.model_call c
                JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id)
                JOIN runtime.run r USING(environment_id,organization_id,run_id)
                WHERE r.environment_id=:environment AND r.organization_id=:organization
                  AND r.status IN ('Expired','Cancelled') AND c.send_state='Sending'
                  AND r.admission->'schema_debug'->'workflow'->'model_nodes' ? s.node_key
                  AND c.executor_id=r.executor_id AND {WORKFLOW_CALL_KEY}
                ORDER BY r.finished_at,r.run_id,c.call_id LIMIT 1 FOR UPDATE OF r SKIP LOCKED
            """), {"environment": environment_id, "organization": organization_id}).one_or_none()
            if item is None:
                return False
            return self._record_unconfirmed_in_transaction(
                connection, RunScope(environment_id, organization_id, item.run_id), item.call_id,
            )

    def _record_unconfirmed_in_transaction(
        self, connection: Connection, scope: RunScope, call_id: UUID,
    ) -> bool:
        current = self.meter.call(connection, scope, call_id, lock_run=True)
        if current["send_state"] != "Sending":
            return False
        self.meter.mark_send_unknown(connection, scope, call_id, int(current["version"]))
        return True

    def _workflow_receipt_binding(
        self, connection: Connection, context: TrustedExecutionContext,
        scope: RunScope, call: ModelCallView,
    ) -> tuple[BoundModel, ProviderEndpoint]:
        row = connection.execute(text("""
            SELECT b.*,a.document,r.configuration_ref,r.definition
            FROM runtime.step s JOIN model_gateway.run_binding b
              USING(environment_id,organization_id,run_id,node_key)
            JOIN model_gateway.activation a
              USING(environment_id,organization_id,model_id,revision,activation_id)
            JOIN model_gateway.model_revision r
              USING(environment_id,organization_id,model_id,revision)
            WHERE s.environment_id=:environment_id AND s.organization_id=:organization_id
              AND s.run_id=:run_id AND s.step_id=:step AND b.capability='LLM'
        """), {**scope.parameters(), "step": call.step_id}).one_or_none()
        if row is None or row.manifest_id != call.execution_manifest_id:
            raise PermissionError("原模型调用缺少固定工作流绑定")
        activation = ModelActiveConfiguration.model_validate(row.document)
        definition = ModelConfiguration.model_validate(row.definition)
        if activation.revision != str(row.revision) or activation.definition != definition:
            raise PermissionError("原模型启用记录与配置版本不一致")
        bound = BoundModel(
            model_id=row.model_id, revision=str(row.revision), manifest_id=row.manifest_id,
            node_key=row.node_key, capability=row.capability,
            configuration_ref=row.configuration_ref,
            definition=definition, activation_id=row.activation_id, activation=activation,
        )
        profile = self._workflow_profile(
            connection, context, model_id=bound.model_id, revision=bound.revision,
            verification_id=activation.verification_ref, definition=definition,
        )
        configuration = call.configuration
        if ModelCallConfiguration(
            model_id=bound.model_id, model_revision=bound.revision,
            model_version=definition.model_version, configuration_ref=bound.configuration_ref,
            pricing_version=definition.pricing_version, provider=definition.provider,
            endpoint_ref=definition.endpoint_ref, region=definition.region,
            credential_ref=definition.credential_ref,
            credential_version=configuration.credential_version,
        ) != configuration:
            raise PermissionError("原调用登记的模型配置不一致")
        endpoint = self.endpoint_for(bound)
        if endpoint.model_dump(mode="json", exclude={"protocol"}) != profile.endpoint.model_dump(
            mode="json"
        ):
            raise PermissionError("当前供应商地址与原调用登记地址不一致")
        return bound, endpoint

    def _original_receipt_binding(
        self, connection: Connection, scope: RunScope, call: ModelCallView,
    ) -> tuple[BoundModel, ProviderEndpoint]:
        configuration = call.configuration
        row = connection.execute(
            text(
                "SELECT v.manifest_id,v.node_key,v.capability,r.configuration_ref,r.definition,"
                "c.content FROM model_gateway.verification_execution v "
                "JOIN model_gateway.model_revision r USING "
                "(environment_id,organization_id,model_id,revision) "
                "JOIN assets.revision a ON (a.environment_id,a.organization_id,a.asset_revision_id,"
                "a.revision,a.checksum)=(v.environment_id,v.organization_id,v.profile_ref,"
                "v.profile_version,v.profile_digest) "
                "JOIN assets.content c "
                "ON (c.environment_id,c.organization_id,c.content_id,c.checksum)"
                "=(a.environment_id,a.organization_id,a.content_ref,v.profile_digest) "
                "WHERE v.environment_id=:environment_id AND v.organization_id=:organization_id "
                "AND v.run_id=:run_id AND v.step_id=:step_id "
                "AND v.model_id=:model_id AND v.revision=:revision"
            ),
            {
                **scope.parameters(), "step_id": call.step_id, "model_id": configuration.model_id,
                "revision": int(configuration.model_revision),
            },
        ).one_or_none()
        if row is None:
            raise PermissionError("原调用缺少已登记的验证配置")
        profile = ModelVerificationProfileDefinition.model_validate(row.content)
        definition = ModelConfiguration.model_validate(row.definition)
        if (
            row.configuration_ref != configuration.configuration_ref
            or profile.model_id != configuration.model_id
            or profile.model_revision != configuration.model_revision
            or profile.configuration != definition
            or profile.capability != row.capability
            or profile.purpose != call.purpose
            or datetime.now(UTC) >= profile.expires_at
            or ModelCallConfiguration(
                model_id=profile.model_id, model_revision=profile.model_revision,
                model_version=definition.model_version, configuration_ref=row.configuration_ref,
                pricing_version=definition.pricing_version, provider=definition.provider,
                endpoint_ref=definition.endpoint_ref, region=definition.region,
                credential_ref=definition.credential_ref,
                credential_version=configuration.credential_version,
            ) != configuration
        ):
            raise PermissionError("原调用的固定配置或查询期限无效")
        bound = BoundModel(
            model_id=configuration.model_id, revision=configuration.model_revision,
            manifest_id=row.manifest_id, node_key=row.node_key, capability=row.capability,
            configuration_ref=row.configuration_ref, definition=definition,
            activation_id=None, activation=None,
        )
        endpoint = self.endpoint_for(bound)
        if endpoint.model_dump(mode="json", exclude={"protocol"}) != profile.endpoint.model_dump(
            mode="json"
        ):
            raise PermissionError("当前供应方地址与原调用登记地址不一致")
        return bound, endpoint

    def _workflow_profile(
        self, connection: Connection, context: TrustedExecutionContext, *,
        model_id: UUID, revision: str, verification_id: UUID, definition: ModelConfiguration,
    ) -> ModelVerificationProfileDefinition:
        content = connection.execute(text("""
            SELECT c.content FROM model_gateway.verification_execution v
            JOIN assets.revision a ON (a.environment_id,a.organization_id,a.asset_revision_id,
                a.revision,a.checksum)=(v.environment_id,v.organization_id,v.profile_ref,
                v.profile_version,v.profile_digest)
            JOIN assets.content c ON (c.environment_id,c.organization_id,c.content_id,c.checksum)
                =(a.environment_id,a.organization_id,a.content_ref,v.profile_digest)
            WHERE v.environment_id=:environment AND v.organization_id=:organization
              AND v.verification_id=:verification AND v.model_id=:model AND v.revision=:revision
              AND v.capability='LLM' AND a.status='Published'
              AND a.kind='MODEL_VERIFICATION_PROFILE' AND c.kind=a.kind
            FOR SHARE OF a
        """), {
            "environment": context.environment_id, "organization": context.organization_id,
            "verification": verification_id, "model": model_id, "revision": int(revision),
        }).scalar_one_or_none()
        if content is None:
            raise ModelInputError("已启用模型缺少固定的已发布验证配置")
        profile = ModelVerificationProfileDefinition.model_validate(content)
        if (
            profile.model_id != model_id or profile.model_revision != revision
            or profile.configuration != definition or profile.capability != "LLM"
            or profile.purpose != context.purpose
            or not profile.valid_from <= datetime.now(UTC) < profile.expires_at
        ):
            raise ModelInputError("模型验证配置与当前修订、用途或有效期不一致")
        return profile

    def require_workflow_policy(
        self, context: TrustedExecutionContext, application_id: UUID, budget_scope_id: UUID,
        policy: ApplicationInferencePolicy, region: str,
    ) -> None:
        if self.access is None or self.credentials is None:
            raise ModelInputError("模型工作流缺少调用授权或凭证管理")
        selected = policy.primary_model
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, context.environment_id, context.organization_id)
            self.authorize(connection, context, selected.resource_id, "model.call")
            model = self.registry.current(
                connection, context.environment_id, context.organization_id, selected.resource_id,
            )
            active = model.active_configuration
            if model.status is not ModelStatus.Enabled or active is None or (
                active.revision, active.definition.region
            ) != (selected.version, region):
                raise ModelInputError("应用处理区域或固定模型修订与启用配置不一致")
            self.access.require(
                connection, context, model_id=selected.resource_id,
                model_revision=int(selected.version), application_id=application_id,
                budget_scope_id=budget_scope_id, purpose=context.purpose,
            )
            self.credentials.require_ready(connection, context, selected.resource_id)
            profile = self._workflow_profile(
                connection, context, model_id=selected.resource_id, revision=selected.version,
                verification_id=active.verification_ref, definition=active.definition,
            )
            if (
                profile.pricing.currency != "CNY"
                or policy.max_output_tokens > profile.capacity.output_tokens
                or policy.max_output_tokens > profile.capacity.context_tokens
            ):
                raise ModelInputError("应用计价或输出预留与已验证模型容量不一致")

    @staticmethod
    def _workflow_admission(
        connection: Connection, lease: JobLease, request: WorkflowGatewayRequest,
    ) -> None:
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        row = connection.scalar(text("""
            SELECT COALESCE(
                admission->'schema_debug'->'workflow',
                admission->'published_workflow'->'workflow'
            ) FROM runtime.run
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND run_id=:run_id
        """), scope.parameters())
        if not isinstance(row, dict):
            raise PermissionError("当前运行步骤缺少固定的模型配置")
        config = cast(dict[str, JsonValue], row)
        model_nodes = config.get("model_nodes")
        if not isinstance(model_nodes, list) or request.selection.node_key not in model_nodes:
            raise PermissionError("当前运行步骤缺少固定的模型配置")
        policy = ApplicationInferencePolicy.model_validate(config["model_policy"])
        if (
            request.selection.capability != "LLM"
            or request.selection.model_id != policy.primary_model.resource_id
            or request.selection.revision != policy.primary_model.version
            or str(request.budget_scope_id) != config["model_budget_scope_id"]
            or request.max_output_tokens != policy.max_output_tokens
            or request.reservation_amount != Decimal(policy.max_cost_cny)
            or request.timeout_seconds > policy.timeout_seconds
        ):
            raise PermissionError("当前模型请求与原运行固定推理策略不一致")

    def _invoke(
        self,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: GatewayRequest | AgentGatewayRequest | WorkflowGatewayRequest,
        verification: ModelVerificationInput | None,
        prepare: Callable[[Connection], UUID] | None,
        *,
        builder: ContextBuilder | None = None,
        prepared_originals: tuple[PreparedRunOriginal, ...] = (),
        report_unknown: bool = False,
        workflow_guard: Callable[[Connection], bool | None] | None = None,
        workflow_input: Callable[[Connection], tuple[JsonValue, TextCapacityLimits]] | None = None,
    ) -> GatewayResult | None:
        if (lease.environment_id, lease.organization_id) != (
            context.environment_id,
            context.organization_id,
        ):
            raise PermissionError("模型调用执行资格与当前范围不一致")
        payload: JsonValue = None
        serialized_payload: str | None = None
        if isinstance(request, GatewayRequest):
            payload = deepcopy(request.input)
            serialized_payload = serialize_model_input(payload)
            if serialized_payload != request.serialized_input:
                raise ModelInputError("容量核算正文与模型输入不一致")
        elif isinstance(request, WorkflowGatewayRequest):
            payload = deepcopy(request.input)
            serialized_payload = serialize_model_input(payload)
        selection = request.selection
        if (selection.model_id, selection.revision) == (UUID(int=0), "0"):
            raise ModelInputError("模型选择无效")
        now = datetime.now(UTC)
        if request.attribution.captured_at > now:
            raise ModelInputError("费用归属快照时点晚于当前时间")
        call_id = uuid4()
        trace = uuid4()
        span = uuid4()
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, context.environment_id, context.organization_id)
            if isinstance(request, WorkflowGatewayRequest):
                if workflow_guard is None:
                    raise PermissionError("模型工作流缺少当前来源授权")
                if (
                    not self.bindings.queue.has_current(connection, lease)
                    or workflow_guard(connection) is False
                ):
                    return None
            if prepare is not None:
                status = connection.execute(
                    text("SELECT status FROM runtime.run WHERE environment_id=:environment_id "
                         "AND organization_id=:organization_id AND run_id=:run_id FOR UPDATE"),
                    RunScope(
                        lease.environment_id, lease.organization_id, lease.run_id,
                    ).parameters(),
                ).scalar_one()
                if status in TERMINAL_STATES:
                    return None
                prepare(connection)
            if verification is None:
                self.authorize(connection, context, selection.model_id, "model.call")
                bound = self.bindings.bind(connection, lease, selection)
            else:
                if (
                    not isinstance(request, GatewayRequest)
                    or self.verification_guard is None
                    or self.access is None
                    or self.credentials is None
                ):
                    raise ModelInputError("模型验证执行尚未配置")
                self.authorize(connection, context, selection.model_id, "model.verify")
                bound = self.bindings.bind_verification(connection, lease, selection)
                self.verification_guard(connection, context, lease, request, verification, bound)
            application_id, _initiator, run_purpose = self._run_identity(connection, lease, context)
            if (application_id, run_purpose or request.purpose) != (
                request.application_id,
                request.purpose,
            ):
                raise PermissionError("模型调用应用、用途与原Run不一致")
            if self.access is not None:
                self.access.require(
                    connection,
                    context,
                    model_id=selection.model_id,
                    model_revision=int(bound.revision),
                    application_id=application_id,
                    budget_scope_id=request.budget_scope_id,
                    purpose=request.purpose,
                )
            if self.credentials is not None:
                self.credentials.require_ready(connection, context, selection.model_id)
            self.policy_guard(connection, context, bound)
            profile = None
            if isinstance(request, WorkflowGatewayRequest):
                self._workflow_admission(connection, lease, request)
                if bound.activation is None:
                    raise ModelInputError("模型工作流需要已启用的模型修订")
                profile = self._workflow_profile(
                    connection, context, model_id=bound.model_id, revision=bound.revision,
                    verification_id=bound.activation.verification_ref, definition=bound.definition,
                )
                capacity = TextCapacityLimits.model_validate(profile.capacity.model_dump())
                if request.currency != profile.pricing.currency:
                    raise ModelInputError("应用预算币种与模型当前计价不一致")
                if workflow_input is not None:
                    payload, context_capacity = workflow_input(connection)
                    serialized_payload = serialize_model_input(payload)
                    capacity = TextCapacityLimits(
                        input_tokens=min(capacity.input_tokens, context_capacity.input_tokens),
                        output_tokens=min(capacity.output_tokens, context_capacity.output_tokens),
                        context_tokens=min(
                            capacity.context_tokens, context_capacity.context_tokens,
                        ),
                    )
            else:
                capacity = request.capacity
            if isinstance(request, AgentGatewayRequest):
                if builder is None:
                    raise ModelInputError("Agent 上下文组装尚未配置")
                agent_input = builder.build(
                    connection, context, lease, selection, capacity, request.budget_scope_id,
                    request.skill_id, skill_file_paths=request.skill_file_paths,
                    prepared_originals=prepared_originals,
                )
                payload = agent_input.payload
                capacity = agent_input.capacity
                serialized_payload = serialize_model_input(payload)
            assert serialized_payload is not None
            tokenizer = self.tokenizer_for(bound)
            if profile is not None and (
                tokenizer.definition.model_dump(mode="json")
                != profile.tokenizer.model_dump(mode="json")
            ):
                raise ModelInputError("模型 Tokenizer 与已验证配置不一致")
            tokenizer.assess(
                serialized_payload, request.max_output_tokens, capacity
            )
            endpoint = self.endpoint_for(bound)
            if (
                endpoint.environment_id,
                endpoint.organization_id,
                endpoint.provider,
                endpoint.region,
            ) != (
                context.environment_id,
                context.organization_id,
                bound.definition.provider,
                bound.definition.region,
            ):
                raise ModelInputError("模型服务地址与登记提供方或区域不一致")
            if endpoint.timeout_ms != bound.definition.timeout_ms:
                raise ModelInputError("模型服务超时与登记配置不一致")
            if isinstance(request, WorkflowGatewayRequest):
                assert profile is not None
                if endpoint.model_dump(mode="json", exclude={"protocol"}) != profile.endpoint.model_dump(
                    mode="json"
                ):
                    raise ModelInputError("模型服务地址与已验证配置不一致")
                endpoint = endpoint.model_copy(update={
                    "timeout_ms": min(endpoint.timeout_ms, request.timeout_seconds * 1000),
                })
            resolved = self.secrets.resolve(
                bound.definition.credential_ref,
                context.environment_id,
                endpoint.credential_purpose,
            )
            if resolved.credential_ref != bound.definition.credential_ref:
                raise PermissionError("供应商凭证引用与模型配置不一致")
            scope = RunScope(context.environment_id, context.organization_id, lease.run_id)
            self.meter.bind_run(connection, scope, request.budget_scope_id, request.attribution)
            configuration = ModelCallConfiguration(
                model_id=selection.model_id,
                model_revision=selection.revision,
                model_version=bound.definition.model_version,
                configuration_ref=bound.configuration_ref,
                pricing_version=bound.definition.pricing_version,
                provider=bound.definition.provider,
                endpoint_ref=bound.definition.endpoint_ref,
                region=bound.definition.region,
                credential_ref=bound.definition.credential_ref,
                credential_version=resolved.version_id,
            )
            preparation = CallPreparation(
                call_id=call_id,
                run_id=lease.run_id,
                step_id=lease.step_id,
                invocation_key=request.invocation_key,
                request_hash=parameter_digest(
                    {
                        "model": str(selection.model_id),
                        "revision": selection.revision,
                        "input": serialized_payload,
                        "output": request.max_output_tokens,
                        "invocation": request.invocation_key,
                    }
                ),
                original_call_id=None,
                executor_id=context.executor_id,
                model_id=selection.model_id,
                model_revision=int(selection.revision),
                model_version=bound.definition.model_version,
                pricing_version=bound.definition.pricing_version,
                trace_id=trace,
                span_id=span,
                configuration=configuration.model_dump(mode="json"),
                native_unit=bound.definition.native_unit,
                currency=request.currency,
                reservation_amount=request.reservation_amount,
            )
            prepared = self.meter.prepare(connection, scope, preparation)
            if prepared["send_state"] in {"Sent", "NotSent", "SendUnknown"}:
                return GatewayResult(
                    call=self.queries.call(context, prepared["call_id"]), replayed=True
                )
            if (
                prepared["send_state"] == "Sending"
                and isinstance(request, WorkflowGatewayRequest)
                and lease.fence > 1
            ):
                self.meter.mark_send_unknown(
                    connection, scope, prepared["call_id"], int(prepared["version"]),
                )
                return GatewayResult(
                    call=self.queries.call(context, prepared["call_id"], connection=connection),
                    replayed=True,
                )
            if prepared["send_state"] == "Sending":
                raise ModelInputError("原模型调用正在发送，不能重复发送")
            if isinstance(request, WorkflowGatewayRequest):
                self.bindings.queue.renew_in_transaction(
                    connection, lease, max(30, request.timeout_seconds + 5),
                )
            self.meter.begin_send(connection, scope, prepared["call_id"])
            invocation = ProviderInvocation(
                call_id=prepared["call_id"],
                model_version=bound.definition.model_version,
                capability=selection.capability,
                input=payload,
                max_output_units=request.max_output_tokens,
                trace_id=trace.hex,
                span_id=span.hex[:16],
                initiator_id=context.initiator_id,
                executor_id=context.executor_id,
                run_id=lease.run_id,
                step_id=lease.step_id,
            )
            transport = self.transport_for(endpoint)
            secret = resolved.value
            rate_fields = self._rate_fields(connection, context, bound)
        try:
            reply = transport.invoke(invocation, secret)
        except Exception as error:
            with self.engine.begin() as connection:
                self._record_unconfirmed_in_transaction(connection, scope, invocation.call_id)
            if prepare is not None or report_unknown:
                return GatewayResult(
                    call=self.queries.call(context, invocation.call_id), replayed=False,
                )
            raise ModelSendUnknown("模型请求发送后未取得确定回执", invocation.call_id) from error
        if reply.status == "Unknown":
            with self.engine.begin() as connection:
                self._record_unconfirmed_in_transaction(connection, scope, invocation.call_id)
            if prepare is not None or report_unknown:
                return GatewayResult(
                    call=self.queries.call(context, invocation.call_id), replayed=False,
                )
            raise ModelSendUnknown("模型服务返回结果未知", invocation.call_id)
        with self.engine.begin() as connection:
            current = self.meter.call(connection, scope, invocation.call_id, lock_run=True)
            self.registry.record_response(
                connection,
                context.environment_id,
                context.organization_id,
                reply,
            )
            evidence = self._evidence(context, reply, bound, request.currency, rate_fields)
            self.meter.apply_evidence(
                connection,
                scope,
                invocation.call_id,
                evidence,
                int(current["usage_version"]),
            )
        return GatewayResult(call=self.queries.call(context, invocation.call_id), replayed=False)

    def _evidence(
        self,
        context: TrustedExecutionContext,
        reply: ProviderReply,
        bound: BoundModel,
        currency: str,
        rate_fields: set[str],
    ) -> UsageEvidence:
        if reply.status == "NotSent":
            return UsageEvidence(
                source_key=reply.source_key,
                kind="USAGE",
                evidence_ref=reply.evidence_ref,
                actor_id=context.executor_id,
                reason="模型服务确认未发送",
                provider_request_id=None,
                send_state="NotSent",
                usage_state="Reconciled",
                native_usage=(),
                input_units=None,
                output_units=None,
                actual_amount=Decimal(0),
                currency=currency,
                raw_usage=reply.raw_usage,
                settlement_amount=None,
            )
        measurements = list(reply.native_usage)
        provided = {item.source_field for item in measurements}
        for source_field in sorted(rate_fields):
            if source_field not in provided:
                measurements.append(
                    NativeMeasurement(
                        source_field=source_field,
                        native_unit=bound.definition.native_unit,
                        quantity=None,
                        state=MeteringUsageState.Unknown,
                        category=MeteringUsageCategory.OTHER,
                        accounting_role=MeteringUsageRole.UNKNOWN,
                        included_in=[],
                        reason="供应方未返回该原生字段",
                        evidence_ref=reply.source_key,
                    )
                )
        return UsageEvidence(
            source_key=reply.source_key,
            kind="USAGE",
            evidence_ref=reply.evidence_ref,
            actor_id=context.executor_id,
            reason="模型网关原回执计量",
            provider_request_id=reply.provider_request_id,
            send_state="Sent",
            usage_state=reply.usage_state,
            native_usage=tuple(measurements),
            input_units=reply.input_units,
            output_units=reply.output_units,
            actual_amount=None,
            currency=currency,
            raw_usage=reply.raw_usage,
            settlement_amount=None,
        )

    def _rate_fields(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        bound: BoundModel,
    ) -> set[str]:
        document = connection.execute(
            text(
                "SELECT definition FROM metering.pricing WHERE environment_id=:environment "
                "AND organization_id=:organization AND pricing_version=:pricing"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "pricing": bound.definition.pricing_version,
            },
        ).scalar_one()
        return {rate.source_field for rate in PriceDefinition.model_validate(document).rates}

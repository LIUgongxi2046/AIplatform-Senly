from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text, update

from senly.contracts.governance_upgrade_models import ActionProposal
from senly.contracts.tool_models import Status1
from senly.identity.models import TrustedExecutionContext
from senly.integration.action_api import read_action_facts
from senly.integration.action_intents import (
    record_dispatch,
    record_source_outcome,
    record_source_receipt,
)
from senly.ontology.governance_store import lock_graph, scoped, table
from senly.ontology.graph import read_source_version
from senly.ontology.proposals import (
    STAGE_SCHEMA,
    _approver,
    _rule,
    proposal_view,
    publish_proposal,
    settle_original,
)
from senly.ontology.service import OntologyFailure
from senly.runtime.admission import ActionPublication
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import RunService
from senly.tooling.models import CallOutcome, ToolCallInput
from senly.tooling.service import Tooling


class SourceReceipt(BaseModel):
    model_config = ConfigDict(extra="allow")
    source_receipt_ref: str = Field(min_length=1, max_length=256, pattern=r"\S")
    source_state: str = Field(min_length=1, max_length=256, pattern=r"\S")
    source_version: str = Field(min_length=1, max_length=256, pattern=r"\S")


@dataclass(frozen=True)
class DispatchClaim:
    proposal: ActionProposal
    tool_context: TrustedExecutionContext
    tool_id: str
    completion_schema: str


class OntologyDispatch:
    def __init__(self, runs: RunService, tooling: Tooling) -> None:
        self.runs = runs
        self.tooling = tooling
        runs.results.registry.require_schema_references((STAGE_SCHEMA,))
        runs.results.schema_versions[STAGE_SCHEMA] = "1.8.0"

    def _claim(self, original: ActionProposal, context: TrustedExecutionContext,
               authorize_tool: Callable[[UUID], TrustedExecutionContext]) -> DispatchClaim | None:
        scope = RunScope(context.environment_id, context.organization_id, original.run_id)
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            run = self.runs.stream.locked_run(connection, scope)
            lock_graph(connection, context)
            relation = table(connection, "action_proposal")
            conditions = [*scoped(relation, context), relation.c.run_id == scope.run_id,
                          relation.c.proposal_id == original.proposal_id]
            row = connection.execute(
                select(relation).where(*conditions).with_for_update(),
            ).mappings().one()
            if row["state"] != "Approved":
                return None
            if (row["approver_id"], run["purpose"]) != (context.executor_id, context.purpose):
                raise PermissionError("当前审批人与原提案用途不一致")
            approval = connection.execute(text("""
                SELECT decision_ref, document FROM runtime.wait WHERE environment_id=:environment_id
                  AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id
                  AND wait_id=:wait_id AND status='Resolved'
                  AND decision_document->'decision'->'decision'->>'kind'='APPROVE'
            """), {
                **scope.parameters(), "step_id": row["step_id"], "wait_id": row["wait_id"],
            }).one_or_none()
            if approval is None or approval.document["parameter_hash"] != row["params_digest"]:
                raise PermissionError("缺少同一参数版本的原审批回执")
            current = read_source_version(connection, context, row["target_object_id"], lock=True)
            if (
                current["source_version"] != row["staged_source_version"]
                or run["deadline_at"] <= datetime.now(UTC)
            ):
                stale = connection.execute(update(relation).where(*conditions).values(
                    state="Failed", current_source_version=current["source_version"],
                    version=row["version"] + 1, updated_at=datetime.now(UTC),
                ).returning(relation)).mappings().one()
                result = proposal_view(stale)
                publish_proposal(connection, self.runs, scope, result)
                settle_original(connection, self.runs, scope, result)
                return None
            node_key = connection.scalar(text("""
                SELECT node_key FROM runtime.step WHERE environment_id=:environment_id
                  AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id
            """), {**scope.parameters(), "step_id": row["step_id"]})
            node = next(item for item in run["admission"]["nodes"] if item["node_key"] == node_key)
            publication = ActionPublication(**{
                name: UUID(value) for name, value in node["action"].items()
            })
            rule = _rule(connection, context, publication, current["source_id"])
            if _approver(connection, context, rule.approval_policy_ref) != context.executor_id:
                raise PermissionError("原审批人的当前授权已经变化")
            tool_id = connection.scalar(text("""
                SELECT tool_id FROM tooling.tool
                WHERE environment_id=:environment AND organization_id=:organization
                  AND resource_id=:tool AND revision=:revision
            """), {
                "environment": str(context.environment_id),
                "organization": str(context.organization_id),
                "tool": rule.tool_binding.resource_id, "revision": int(rule.tool_binding.revision),
            })
            tool_context = authorize_tool(rule.tool_binding.resource_id)
            if (tool_context.environment_id, tool_context.organization_id, tool_context.purpose,
                    tool_context.resource_id, tool_context.action) != (
                context.environment_id, context.organization_id, context.purpose,
                rule.tool_binding.resource_id, "tool.invoke",
            ):
                raise PermissionError("当前写回工具授权与原提案不一致")
            action_id = uuid4()
            record_dispatch(connection, scope, publication, step_id=row["step_id"],
                            action_id=action_id,
                            business_key=row["business_key"], parameter_hash=row["params_digest"],
                            approval_ref=approval.decision_ref,
                            source_request_id=row["business_key"])
            dispatched = connection.execute(update(relation).where(*conditions).values(
                state="Dispatching", cp03_action_id=action_id,
                version=row["version"] + 1, updated_at=datetime.now(UTC),
            ).returning(relation)).mappings().one()
            proposal = proposal_view(dispatched)
            publish_proposal(connection, self.runs, scope, proposal)
            return DispatchClaim(
                proposal, tool_context, tool_id, rule.completion_evidence_schema_ref,
            )

    async def dispatch_pending(self, worker: TrustedExecutionContext,
                               authorize_tool: Callable[[UUID], TrustedExecutionContext],
                               headers: dict[str, str]) -> bool:
        if (worker.action, worker.resource_id) != ("ontology.dispatch", worker.organization_id):
            raise PermissionError("后台写回需要专用组织授权")
        scope = RunScope(worker.environment_id, worker.organization_id, UUID(int=0))
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            candidate = connection.execute(text("""
                SELECT p.*, w.decision_document->'context' AS approver_context
                FROM ontology.action_proposal p JOIN runtime.wait w
                  USING (environment_id, organization_id, run_id, step_id, wait_id)
                WHERE p.environment_id=:environment_id AND p.organization_id=:organization_id
                  AND p.state='Approved' AND w.status='Resolved'
                  AND w.decision_document->'context'->>'purpose'=:purpose
                  AND EXISTS (SELECT 1 FROM runtime.stream_event event JOIN runtime.outbox outbox
                    USING (environment_id, organization_id, event_id)
                    WHERE event.environment_id=p.environment_id
                      AND event.organization_id=p.organization_id
                      AND event.run_id=p.run_id AND outbox.event_type='action.updated'
                      AND event.event->'data'->>'object_id'=p.proposal_id::text
                      AND event.event->'data'->>'version'=p.version::text)
                ORDER BY p.updated_at, p.proposal_id LIMIT 1
            """), scope.parameters() | {"purpose": worker.purpose}).mappings().one_or_none()
        if candidate is None:
            return False
        approval = TrustedExecutionContext.model_validate(candidate["approver_context"])

        def check_worker_tool(resource: UUID) -> TrustedExecutionContext:
            current = authorize_tool(resource)
            if current.executor_id != worker.executor_id:
                raise PermissionError("后台写回工具与当前服务身份不一致")
            return current

        await self.dispatch(proposal_view(candidate), approval, check_worker_tool, headers)
        return True

    async def dispatch(self, proposal: ActionProposal, context: TrustedExecutionContext,
                       authorize_tool: Callable[[UUID], TrustedExecutionContext],
                       headers: dict[str, str]) -> None:
        scope = RunScope(context.environment_id, context.organization_id, proposal.run_id)
        with self.runs.plugin_outbound(context, scope):
            claim = self._claim(proposal, context, authorize_tool)
            if claim is None:
                return
            original = claim.proposal
            call = await self.tooling.call_tool(
                claim.tool_context, claim.tool_id, ToolCallInput(
                    arguments=original.parameters, idempotency_key=original.business_key,
                    approval_ref=self.tooling.confirmation_ref(original.params_digest),
                ), headers | {
                    "Idempotency-Key": original.business_key,
                    "If-Match": f'"{original.staged_source_version}"',
                }, actor_name=str(claim.tool_context.executor_id),
            )
        status = Status1.Unknown
        receipt = None
        if call.outcome is CallOutcome.REJECTED:
            status = Status1.Rejected
        if (
            call.outcome is CallOutcome.SUCCEEDED and isinstance(call.response, dict)
            and self.runs.results.registry.is_valid_reference(
                claim.completion_schema, call.response,
            )
            and {"source_receipt_ref", "source_state", "source_version"} <= call.response.keys()
        ):
            receipt = SourceReceipt.model_validate(call.response)
            status = Status1.Verified
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            self.runs.stream.locked_run(connection, scope)
            relation = table(connection, "action_proposal")
            conditions = [
                *scoped(relation, context), relation.c.proposal_id == original.proposal_id,
                relation.c.cp03_action_id == original.cp03_action_id,
                relation.c.state == "Dispatching",
            ]
            current = connection.execute(
                select(relation).where(*conditions).with_for_update(),
            ).mappings().one_or_none()
            if current is None:
                return
            if original.cp03_action_id is None:
                raise ValueError("原提案需要已持久化的 CP03 动作编号")
            if receipt is not None:
                record_source_receipt(connection, scope.environment_id, scope.organization_id,
                                      original.cp03_action_id,
                                      source_event_id=receipt.source_receipt_ref,
                                      source_version=receipt.source_version,
                                      source_state=receipt.source_state,
                                      payload_ref=call.call_id,
                                      received_at=call.executed_at or datetime.now(UTC))
            record_source_outcome(
                connection, scope.environment_id, scope.organization_id,
                original.cp03_action_id, status,
            )
            state = {
                Status1.Rejected: "Failed", Status1.Unknown: "Unknown",
                Status1.Verified: "Verified",
            }[status]
            updated = connection.execute(update(relation).where(*conditions).values(
                state=state,
                source_receipt_ref=receipt.source_receipt_ref if receipt is not None else None,
                version=current["version"] + 1, updated_at=datetime.now(UTC),
            ).returning(relation)).mappings().one()
            result = proposal_view(updated)
            publish_proposal(connection, self.runs, scope, result)
            settle_original(connection, self.runs, scope, result)

    def query_action(self, proposal: ActionProposal,
                     context: TrustedExecutionContext) -> ActionProposal:
        scope = RunScope(context.environment_id, context.organization_id, proposal.run_id)
        if proposal.cp03_action_id is None:
            raise OntologyFailure(
                409, "ONTOLOGY_ORIGINAL_ACTION_MISSING", "当前提案缺少原 CP03 动作编号",
            )
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            self.runs.stream.locked_run(connection, scope)
            relation = table(connection, "action_proposal")
            conditions = [
                *scoped(relation, context), relation.c.proposal_id == proposal.proposal_id,
                          relation.c.approver_id == context.executor_id,
                          relation.c.cp03_action_id == proposal.cp03_action_id]
            row = connection.execute(
                select(relation).where(*conditions).with_for_update(),
            ).mappings().one()
            if row["version"] != int(proposal.version):
                raise OntologyFailure(409, "VERSION_CONFLICT", "提案版本已经更新")
            recovery = (
                row["state"] == "Dispatching"
                and row["updated_at"] + timedelta(minutes=5) < datetime.now(UTC)
            )
            if row["state"] != "Unknown" and not recovery:
                raise OntologyFailure(409, "ONTOLOGY_PROPOSAL_STATE", "当前提案不需要原动作核查")
            action = read_action_facts(connection, context, proposal.cp03_action_id)
            if action.status is Status1.Verified and action.receipt_refs:
                state, receipt = "Verified", action.receipt_refs[0].root
            elif action.status in {Status1.Rejected, Status1.NotExecuted}:
                state, receipt = "Failed", None
            elif recovery:
                state, receipt = "Unknown", None
                record_source_outcome(connection, scope.environment_id, scope.organization_id,
                                      proposal.cp03_action_id, Status1.Unknown)
            else:
                return proposal_view(row)
            updated = connection.execute(update(relation).where(*conditions).values(
                state=state, source_receipt_ref=receipt, version=row["version"] + 1,
                updated_at=datetime.now(UTC),
            ).returning(relation)).mappings().one()
            result = proposal_view(updated)
            publish_proposal(connection, self.runs, scope, result)
            settle_original(connection, self.runs, scope, result)
            return result

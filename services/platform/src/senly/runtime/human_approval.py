from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.core_models import Kind1, WaitDecision1, WaitDecisionResult
from senly.contracts.runtime_models import WaitResult

from .results import ResultStore, RunScope

APPROVAL_QUEUE = "agent-human-approval"
APPROVAL_COMPLETION = "urn:senly:runtime:human-approval:1.0.0"
APPROVAL_RECEIPT = "urn:senly:lld:core:1.0.0#/$defs/WaitDecisionResult"


class HumanApprovalPublication(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    prompt_text: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    timeout_seconds: int = Field(ge=1)


def approval_wait(connection: Connection, scope: RunScope, step_id: UUID) -> WaitResult | None:
    document = connection.execute(text(
        "SELECT document FROM runtime.wait WHERE environment_id=:environment_id "
        "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id "
        "AND kind='HUMAN'"
    ), {**scope.parameters(), "step_id": step_id}).scalar_one_or_none()
    return WaitResult.model_validate(document) if document is not None else None


def verify_approval_completion(
    connection: Connection, scope: RunScope, results: ResultStore,
) -> bool:
    row = connection.execute(text(
        "SELECT s.step_id,s.result_ref,w.document,w.decision_document "
        "FROM runtime.step s JOIN runtime.wait w "
        "USING(environment_id,organization_id,run_id,step_id) "
        "WHERE s.environment_id=:environment_id AND s.organization_id=:organization_id "
        "AND s.run_id=:run_id AND s.status='Succeeded' AND w.status='Resolved' AND w.kind='HUMAN'"
    ), scope.parameters()).one_or_none()
    if row is None or row.result_ref is None or row.decision_document is None:
        return False
    wait = WaitResult.model_validate(row.document)
    if wait.question is None or wait.object_id != scope.run_id or wait.decision_ref is None:
        return False
    decision = results.registry.decode_wait_decision(
        row.decision_document["decision"], question_type=wait.question.question_type.value,
        parameter_hash=wait.parameter_hash, expected_version=str(int(wait.version) - 1),
    ).decision
    if not isinstance(decision, WaitDecision1) or decision.kind is not Kind1.APPROVE:
        return False
    receipt = results.row(connection, scope, row.result_ref)
    return (
        (receipt["schema_id"], receipt["resource_type"], receipt["object_id"])
        == (APPROVAL_RECEIPT, "step_output", row.step_id)
        and str(receipt["version"]) == wait.version
        and WaitDecisionResult.model_validate(receipt["content"]) == WaitDecisionResult(
            decision_id=wait.decision_ref, version=wait.version,
        )
    )

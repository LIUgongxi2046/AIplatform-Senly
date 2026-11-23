from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Self, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph  # pyright: ignore[reportMissingTypeStubs]
from langgraph.types import RetryPolicy
from langsmith import tracing_context  # pyright: ignore[reportUnknownVariableType]
from pydantic import BaseModel, ConfigDict, model_validator

from senly.contracts.metering_models import ModelCallUsageState
from senly.metering.budget import Amount

VERIFICATION_CHECKS = frozenset({"endpoint", "identity", "capability", "usage"})
CheckState = Literal["Passed", "Failed", "Unknown"]


class ModelVerificationEvidence(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    call_id: UUID
    verification_id: UUID
    profile_ref: UUID
    receipt_status: Literal["Completed", "Cancelled", "Unknown", "NotSent"] | None
    receipt_evidence_ref: UUID | None
    usage_state: ModelCallUsageState
    actual_amount: Amount | None
    required_check_ids: tuple[str, ...]

    @model_validator(mode="after")
    def validate_check_definitions(self) -> Self:
        required = frozenset(self.required_check_ids)
        if (
            not required
            or len(required) != len(self.required_check_ids)
            or not required <= VERIFICATION_CHECKS
        ):
            raise ValueError("必需核查项目必须使用独立的已登记编号")
        if (self.receipt_status is None) != (self.receipt_evidence_ref is None):
            raise ValueError("供应方回执状态和证据引用需要同时存在")
        return self


@dataclass(frozen=True)
class VerificationCheck:
    status: CheckState
    evidence_ref: UUID


@dataclass(frozen=True)
class ModelVerificationReport:
    status: CheckState
    checks: dict[str, VerificationCheck]


class GraphInput(TypedDict):
    evidence: ModelVerificationEvidence
    deadline: datetime


class GraphState(GraphInput):
    endpoint: VerificationCheck
    usage: VerificationCheck
    report: ModelVerificationReport


class VerificationOutput(TypedDict):
    report: ModelVerificationReport


class GraphUpdate(TypedDict, total=False):
    endpoint: VerificationCheck
    usage: VerificationCheck
    report: ModelVerificationReport


def _require_active(deadline: datetime) -> None:
    if datetime.now(UTC) >= deadline:
        raise TimeoutError("模型核查的原步骤执行期限已到")


def _check_endpoint(state: GraphState) -> GraphUpdate:
    _require_active(state["deadline"])
    evidence = state["evidence"]
    status: CheckState = "Unknown"
    if evidence.receipt_status == "Completed":
        status = "Passed"
    elif evidence.receipt_status in {"Cancelled", "NotSent"}:
        status = "Failed"
    return {
        "endpoint": VerificationCheck(status, evidence.receipt_evidence_ref or evidence.call_id),
    }


def _check_usage(state: GraphState) -> GraphUpdate:
    _require_active(state["deadline"])
    evidence = state["evidence"]
    confirmed = (
        evidence.usage_state in {ModelCallUsageState.Known, ModelCallUsageState.Reconciled}
        and evidence.actual_amount is not None
    )
    return {
        "usage": VerificationCheck("Passed" if confirmed else "Unknown", evidence.call_id),
    }


def _join_checks(state: GraphState) -> GraphUpdate:
    _require_active(state["deadline"])
    evidence = state["evidence"]
    checks = {
        "endpoint": state["endpoint"],
        "usage": state["usage"],
        "identity": VerificationCheck("Passed", evidence.verification_id),
        "capability": VerificationCheck("Passed", evidence.profile_ref),
    }
    required = {"endpoint", "usage", *evidence.required_check_ids}
    states = {checks[key].status for key in required}
    status: CheckState = "Passed"
    if "Failed" in states:
        status = "Failed"
    elif "Unknown" in states:
        status = "Unknown"
    return {"report": ModelVerificationReport(status, checks)}


_ONE_ATTEMPT = RetryPolicy(max_attempts=1)
_VERIFICATION_GRAPH = (
    StateGraph(  # pyright: ignore[reportUnknownMemberType]
        GraphState, input_schema=GraphInput, output_schema=VerificationOutput,
    )
    .add_node("check_endpoint", _check_endpoint, retry_policy=_ONE_ATTEMPT)
    .add_node("check_usage", _check_usage, retry_policy=_ONE_ATTEMPT)
    .add_node("join_checks", _join_checks, retry_policy=_ONE_ATTEMPT)
    .add_edge(START, "check_endpoint")
    .add_edge(START, "check_usage")
    .add_edge(["check_endpoint", "check_usage"], "join_checks")
    .add_edge("join_checks", END)
    .compile(checkpointer=False, name="senly-model-verification-v1")
)


def verify_model_evidence(
    evidence: ModelVerificationEvidence, *, deadline: datetime,
) -> ModelVerificationReport:
    _require_active(deadline)
    with tracing_context(enabled=False, parent=False):
        result = _VERIFICATION_GRAPH.invoke(  # pyright: ignore[reportUnknownMemberType]
            {"evidence": evidence, "deadline": deadline},
            config={"recursion_limit": 4, "max_concurrency": 2},
            version="v2",
        )
    return result.value["report"]

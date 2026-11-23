from enum import Enum
from typing import Annotated, Protocol
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from senly.identity.models import TrustedExecutionContext


class AdoptionFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class RetentionPolicy(Protocol):
    environment_id: UUID
    organization_id: UUID
    retention_policy_id: UUID
    source_ref: str
    valid_from: AwareDatetime
    valid_until: AwareDatetime


class RetentionPolicySource(Protocol):
    def current(self, context: TrustedExecutionContext) -> RetentionPolicy: ...


class ExpansionDecision(Enum):
    APPROVE_AFTER_VERIFICATION = "APPROVE_AFTER_VERIFICATION"
    NEED_EVIDENCE = "NEED_EVIDENCE"
    DEFER = "DEFER"


EXPANSION_DECISION_LABELS = {
    ExpansionDecision.APPROVE_AFTER_VERIFICATION: "验证后批准",
    ExpansionDecision.NEED_EVIDENCE: "补充资料",
    ExpansionDecision.DEFER: "暂缓",
}


class ExpansionReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: UUID | None = None
    new_scope: Annotated[str, Field(min_length=1, max_length=500, pattern="\\S")]
    differences: Annotated[str, Field(min_length=1, max_length=4000, pattern="\\S")]
    tests_and_receivers: Annotated[
        str, Field(min_length=1, max_length=4000, pattern="\\S")
    ]
    budget: Annotated[str, Field(pattern="^[0-9]+(\\.[0-9]{1,2})?$")]
    evidence_refs: Annotated[list[str], Field(min_length=1)]
    reason: Annotated[str, Field(min_length=1, max_length=4000, pattern="\\S")]
    decision: ExpansionDecision
    confirmed: bool


class ExpansionReviewView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    expansion_review_id: UUID
    version: str
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    scene_id: UUID | None
    new_scope: str
    differences: str
    tests_and_receivers: str
    budget: str
    evidence_refs: list[str]
    reason: str
    decision: ExpansionDecision
    decision_label: str
    confirmed: bool


class ExpansionReviewPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ExpansionReviewView]
    next_cursor: str | None
    total: int
    as_of: AwareDatetime

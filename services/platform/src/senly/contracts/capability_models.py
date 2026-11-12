from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AnyUrl, AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class ToolStatus(Enum):
    Draft = "Draft"
    Verified = "Verified"
    Enabled = "Enabled"
    Disabled = "Disabled"


class ModelStatus(Enum):
    Draft = "Draft"
    Verified = "Verified"
    Enabled = "Enabled"
    Retiring = "Retiring"
    Disabled = "Disabled"


class VerificationState(Enum):
    NOT_RUN = "NOT_RUN"
    Pending = "Pending"
    Passed = "Passed"
    Failed = "Failed"
    Unknown = "Unknown"


class GrantStatus(Enum):
    Draft = "Draft"
    Pending = "Pending"
    Approved = "Approved"
    Rejected = "Rejected"
    Revoked = "Revoked"
    Expired = "Expired"
    Superseded = "Superseded"


class GrantResourceKind(Enum):
    API = "API"
    TOOL = "TOOL"
    MODEL = "MODEL"


class CapabilityRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class Protocol(Enum):
    REST = "REST"
    MCP = "MCP"


class SideEffect(Enum):
    READ = "READ"
    PLATFORM_WRITE = "PLATFORM_WRITE"
    EXTERNAL_WRITE = "EXTERNAL_WRITE"


class Mode(Enum):
    NORMAL_EXIT = "NORMAL_EXIT"
    EMERGENCY = "EMERGENCY"


class Kind(Enum):
    PROJECT = "PROJECT"
    TEAM = "TEAM"
    APPLICATION = "APPLICATION"
    SERVICE = "SERVICE"


class Action(RootModel[str]):
    root: Annotated[str, Field(max_length=64, min_length=1)]


class ResourceKind(Enum):
    API = "API"
    TOOL = "TOOL"


class EnforcementState(Enum):
    ENABLED = "ENABLED"
    DISABLED = "DISABLED"


class Decision(Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class Status(Enum):
    Pending = "Pending"
    Passed = "Passed"
    Failed = "Failed"
    NOT_RUN = "NOT_RUN"
    Unknown = "Unknown"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class ResourceKind1(Enum):
    TOOL = "TOOL"
    MODEL = "MODEL"
    ACCESS_GRANT = "ACCESS_GRANT"
    MODEL_ACCESS = "MODEL_ACCESS"


class Kind1(Enum):
    TOOL = "TOOL"
    RESOURCE = "RESOURCE"
    PROMPT = "PROMPT"


class Transport(Enum):
    STREAMABLE_HTTP = "STREAMABLE_HTTP"
    STDIO = "STDIO"


class Version(RootModel[str]):
    root: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class CapabilityError(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class ToolConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identifier: Annotated[str, Field(max_length=128, pattern="^[a-z][a-z0-9_]*$")]
    protocol: Protocol
    api_id: UUID | None
    mcp_service_ref: UUID | None
    operation_id: Annotated[str, Field(max_length=256, min_length=1)]
    endpoint_ref: UUID
    credential_ref: UUID | None
    auth_policy_ref: UUID
    input_schema_ref: UUID
    output_schema_ref: UUID
    result_schema_ref: UUID
    side_effect: SideEffect
    timeout_ms: Annotated[int, Field(ge=1)]
    scope_ref: UUID
    approval_policy_ref: UUID | None
    idempotency_policy_ref: UUID | None
    business_key_schema_ref: UUID | None
    result_query_ref: UUID | None
    postcondition_ref: UUID
    service_objective_ref: UUID
    cost_policy_ref: UUID


class ModelCapability(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=64, min_length=1)]
    input_schema_ref: UUID
    output_schema_ref: UUID
    limits_ref: UUID


class ModelConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Annotated[str, Field(max_length=100, min_length=1)]
    model_version: Annotated[str, Field(max_length=200, min_length=1)]
    endpoint_ref: UUID
    region: Annotated[str, Field(max_length=100, min_length=1)]
    credential_ref: UUID
    auth_policy_ref: UUID
    capabilities: Annotated[list[ModelCapability], Field(min_length=1)]
    input_limits_ref: UUID
    output_limits_ref: UUID
    usage_schema_ref: UUID
    usage_mapping_ref: UUID
    pricing_version: UUID
    native_unit: Annotated[str, Field(max_length=32, min_length=1)]
    data_policy_ref: UUID
    retention_policy_id: UUID
    service_objective_ref: UUID
    timeout_ms: Annotated[int, Field(ge=1)]


class ToolActiveConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ToolConfiguration
    verification_ref: UUID
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    activated_at: AwareDatetime
    activated_by: UUID


class ModelActiveConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ModelConfiguration
    verification_ref: UUID
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    activated_at: AwareDatetime
    activated_by: UUID


class ModelExitPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effective_at: AwareDatetime
    existing_run_set_ref: UUID
    continuation_policy_ref: UUID
    owner_id: UUID
    decision_ref: UUID


class ToolView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    tool_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ToolConfiguration
    status: ToolStatus
    verification_state: VerificationState
    verification_ref: UUID | None
    verification_revision: Version | None
    active_configuration: ToolActiveConfiguration | None
    last_access_request_ref: UUID | None
    impact_snapshot_ref: UUID | None


class ModelView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    model_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ModelConfiguration
    status: ModelStatus
    verification_state: VerificationState
    verification_ref: UUID | None
    verification_revision: Version | None
    active_configuration: ModelActiveConfiguration | None
    exit_plan: ModelExitPlan | None
    last_access_request_ref: UUID | None
    impact_snapshot_ref: UUID | None


class ToolCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    definition: ToolConfiguration


class ToolPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    definition: ToolConfiguration | None = None


class ModelCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    definition: ModelConfiguration


class ModelPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    definition: ModelConfiguration | None = None


class ToolVerificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    profile_ref: UUID
    input_ref: UUID
    scope_ref: UUID
    budget_scope_id: UUID | None


class ModelVerificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    profile_ref: UUID
    input_ref: UUID
    scope_ref: UUID
    budget_scope_id: UUID


class CapabilityEnableInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    verification_ref: UUID
    scope_ref: UUID
    policy_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class ToolDisableInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    policy_ref: UUID
    impact_snapshot_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class ModelDisableInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    mode: Mode
    scope_ref: UUID
    policy_ref: UUID
    impact_snapshot_ref: UUID
    effective_at: AwareDatetime | None
    existing_run_set_ref: UUID | None
    continuation_policy_ref: UUID | None
    owner_id: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class GrantConsumer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    consumer_id: UUID


class GrantRequestDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_kind: GrantResourceKind
    resource_id: UUID
    resource_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    consumer: GrantConsumer
    scope_ref: UUID
    actions: Annotated[list[Action], Field(min_length=1)]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    budget_scope_id: UUID | None
    quota_policy_ref: UUID
    valid_from: AwareDatetime
    expires_at: AwareDatetime
    policy_ref: UUID
    replaces_grant_id: UUID | None
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class GrantRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    grant_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    definition: GrantRequestDefinition
    requested_by: UUID
    requested_at: AwareDatetime | None
    request_ref: UUID
    status: GrantStatus
    enforcement_state: EnforcementState
    verification_state: VerificationState
    verification_ref: UUID | None
    effective: bool
    decision_ref: UUID | None
    decided_by: UUID | None
    decided_at: AwareDatetime | None
    approved_scope_ref: UUID | None
    approved_expires_at: AwareDatetime | None
    policy_version: Version | None
    revocation_ref: UUID | None
    revoked_by: UUID | None
    revoked_at: AwareDatetime | None
    superseded_by: UUID | None


class GrantVerificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grant_id: UUID
    request_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    profile_ref: UUID
    scope_ref: UUID


class GrantEnableInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grant_id: UUID
    request_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    verification_ref: UUID
    scope_ref: UUID
    policy_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class GrantStateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grant_id: UUID
    request_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    policy_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class GrantDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grant_id: UUID
    request_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    resource_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    decision: Decision
    scope_ref: UUID | None
    expires_at: AwareDatetime | None
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    evidence_refs: Annotated[list[EvidenceRef], Field(min_length=1)]


class McpCapabilityDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind1
    name: Annotated[str, Field(max_length=256, min_length=1)]
    description_ref: UUID | None
    input_schema_ref: UUID | None
    output_schema_ref: UUID | None
    resource_uri: AnyUrl | None
    content_ref: UUID | None
    registration_ref: UUID | None


class McpDiscoveryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    service_ref: UUID
    protocol_version: Annotated[str, Field(max_length=32, min_length=1)]
    transport: Transport
    capabilities: list[McpCapabilityDescriptor]
    result_ref: Annotated[str, Field(min_length=1)]


class ToolPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ToolView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ModelPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ModelView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class CapabilityErrorModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class AccessGrantRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_kind: ResourceKind
    resource_id: UUID
    resource_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    consumer: GrantConsumer
    scope_ref: UUID
    actions: Annotated[list[Action], Field(min_length=1)]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    budget_scope_id: UUID | None
    quota_policy_ref: UUID
    valid_from: AwareDatetime
    expires_at: AwareDatetime
    policy_ref: UUID
    replaces_grant_id: UUID | None
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class ModelAccessRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_kind: Literal["MODEL"]
    resource_id: UUID
    resource_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    consumer: GrantConsumer
    scope_ref: UUID
    actions: Annotated[list[Action], Field(min_length=1)]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    budget_scope_id: UUID
    quota_policy_ref: UUID
    valid_from: AwareDatetime
    expires_at: AwareDatetime
    policy_ref: UUID
    replaces_grant_id: UUID | None
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class AccessGrantView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    grant_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    definition: AccessGrantRequestInput
    requested_by: UUID
    requested_at: AwareDatetime | None
    request_ref: UUID
    status: GrantStatus
    enforcement_state: EnforcementState
    verification_state: VerificationState
    verification_ref: UUID | None
    effective: bool
    decision_ref: UUID | None
    decided_by: UUID | None
    decided_at: AwareDatetime | None
    approved_scope_ref: UUID | None
    approved_expires_at: AwareDatetime | None
    policy_version: Version | None
    revocation_ref: UUID | None
    revoked_by: UUID | None
    revoked_at: AwareDatetime | None
    superseded_by: UUID | None


class ModelAccessView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    grant_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    definition: ModelAccessRequestInput
    requested_by: UUID
    requested_at: AwareDatetime | None
    request_ref: UUID
    status: GrantStatus
    enforcement_state: EnforcementState
    verification_state: VerificationState
    verification_ref: UUID | None
    effective: bool
    decision_ref: UUID | None
    decided_by: UUID | None
    decided_at: AwareDatetime | None
    approved_scope_ref: UUID | None
    approved_expires_at: AwareDatetime | None
    policy_version: Version | None
    revocation_ref: UUID | None
    revoked_by: UUID | None
    revoked_at: AwareDatetime | None
    superseded_by: UUID | None


class CapabilityVerificationCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check_id: Annotated[str, Field(max_length=128, min_length=1)]
    required: bool
    status: Status
    checked_at: AwareDatetime | None
    evidence_refs: list[CapabilityRef]
    reason_ref: UUID | None
    error: CapabilityErrorModel | None


class CapabilityVerificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    verification_id: UUID
    resource_kind: ResourceKind1
    resource_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    profile_ref: UUID
    run_id: UUID
    call_ids: list[UUID]
    status: VerificationState
    checks: list[CapabilityVerificationCheck]
    result_ref: Annotated[str, Field(min_length=1)]
    error: CapabilityErrorModel | None


class AccessGrantPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AccessGrantView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ModelAccessPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ModelAccessView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime

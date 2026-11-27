from datetime import date
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from senly.contracts.capability_models import ToolingResourceIdentity


class ToolProtocol(StrEnum):
    REST = "REST"
    MCP = "MCP"


class ToolMode(StrEnum):
    READ = "Read"
    WRITE = "Write"


class ToolStatus(StrEnum):
    DRAFT = "Draft"
    VERIFIED = "Verified"
    ENABLED = "Enabled"
    DISABLED = "Disabled"


class VerificationState(StrEnum):
    NOT_RUN = "NotRun"
    PASSED = "Passed"
    FAILED = "Failed"


class ApiStage(StrEnum):
    DRAFT = "Draft"
    PENDING_VERIFICATION = "PendingVerification"
    PUBLISHED = "Published"
    RETAINED = "Retained"


class ApiDirection(StrEnum):
    PLATFORM = "Platform"
    ENTERPRISE = "Enterprise"


class GrantStatus(StrEnum):
    PENDING = "Pending"
    GRANTED = "Granted"
    REJECTED = "Rejected"
    REVOKED = "Revoked"
    EXPIRED = "Expired"
    SUPERSEDED = "Superseded"


class McpTransport(StrEnum):
    STREAMABLE_HTTP = "StreamableHTTP"
    STDIO = "Stdio"


class McpScope(StrEnum):
    READ_ONLY = "ReadOnly"
    CONFIRM_WRITE = "ConfirmWrite"


class CapabilityKind(StrEnum):
    TOOL = "Tool"
    RESOURCE = "Resource"
    PROMPT = "Prompt"


class Decision(StrEnum):
    ALLOW = "Allow"
    ASK = "Ask"
    DENY = "Deny"


class CallOutcome(StrEnum):
    SUCCEEDED = "Succeeded"
    FAILED = "Failed"
    REJECTED = "Rejected"
    WAITING = "Waiting"
    UNKNOWN = "Unknown"


class VerificationConclusion(StrEnum):
    PASSED = "Passed"
    FAILED = "Failed"
    PENDING = "Pending"
    NOT_EXECUTED = "NotExecuted"


class ToolFieldView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    type: str
    required: bool
    constraint: str


class ToolVersionView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    registered_at: AwareDatetime
    actor: str
    change_note: str
    status: ToolStatus


class ToolPolicyView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    write_mode: Annotated[str, Field(pattern="^(read_only|confirm_and_approval)$")]
    resource_scope: str
    credential_ref: str
    approval_required: bool
    idempotency_key_field: str
    result_query: str
    postcondition: str
    parameter_consistency: str


class ToolView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_id: str
    resource_identity: ToolingResourceIdentity
    name: str
    category: str
    system: str
    protocol: ToolProtocol
    operation: str
    mode: ToolMode
    mode_label: str
    version: str
    status: ToolStatus
    status_label: str
    scope: str
    resource_scope: str
    credential_ref: str
    owner_name: str
    revision: str
    updated_at: AwareDatetime
    api_id: str | None
    mcp_service_id: UUID | None


class CallView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    call_id: UUID
    tool_id: str
    kind: Literal["REST", "MCP"]
    decision: Decision
    decision_reason: str
    outcome: CallOutcome
    outcome_label: str
    http_status: int | None
    parameter_fingerprint: str
    source_version: str | None
    request_revision: int | None
    idempotency_key: str
    request: dict[str, Any] | None
    response: dict[str, Any] | None
    is_error: bool
    reused: bool
    confirmation_ref: str | None
    created_at: AwareDatetime
    executed_at: AwareDatetime | None
    duration_ms: int | None
    actor_name: str


class VerificationCaseView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_code: str
    scenario: str
    parameters: dict[str, Any]
    http_status: int | None
    response: dict[str, Any] | None
    check_result: str
    conclusion: VerificationConclusion
    call_id: UUID | None
    executed_at: AwareDatetime


class VerificationReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_id: str
    tool_version: str
    executed_at: AwareDatetime
    cases: list[VerificationCaseView]
    passed: int
    failed: int
    pending: int
    conclusion: str


class ToolDetailView(ToolView):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    published_fields: list[ToolFieldView]
    policy: ToolPolicyView
    versions: list[ToolVersionView]
    verification_state: VerificationState
    verification: VerificationReport | None
    calls: list[CallView]
    draft_schema: dict[str, Any] | None
    draft_revision: str | None
    draft_owner: str | None
    draft_saved_at: AwareDatetime | None
    policy_draft: ToolPolicyView | None
    policy_draft_owner: str | None
    policy_draft_at: AwareDatetime | None
    can_edit: bool
    can_invoke: bool


class ToolMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tools: int
    controlled_actions: int
    protocols: int
    boundary_cases: int


class ToolPage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[ToolView]
    total: int
    as_of: AwareDatetime
    metrics: ToolMetrics


class ToolSchemaInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_schema: dict[str, Any]
    change_note: Annotated[str, Field(min_length=1, max_length=1000)]


class ToolPolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    resource_scope: Annotated[str, Field(min_length=1, max_length=256)]
    credential_ref: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9._:/-]+$")]
    write_mode: Literal["read_only", "confirm_and_approval"]


class ToolRegistrationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(min_length=1, max_length=200)]
    category: Annotated[str, Field(min_length=1, max_length=64)]
    system: Annotated[str, Field(min_length=1, max_length=200)]
    protocol: ToolProtocol
    operation: Annotated[str, Field(min_length=1, max_length=256)]
    mode: ToolMode
    scope: Annotated[str, Field(min_length=1, max_length=256)]
    resource_scope: Annotated[str, Field(min_length=1, max_length=256)]
    credential_ref: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9._:/-]+$")]
    input_schema: dict[str, Any]
    api_id: str | None = None


class ToolCallInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    arguments: dict[str, Any]
    source_version: Annotated[str | None, Field(max_length=128)] = None
    request_revision: Annotated[int | None, Field(ge=1, le=1000000)] = None
    idempotency_key: Annotated[str, Field(min_length=8, max_length=160, pattern=r"\S")]
    approval_ref: Annotated[str | None, Field(max_length=80)] = None
    confirmation: bool = False
    verification_case: Annotated[str | None, Field(max_length=64)] = None


class ApiMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    total: int
    platform: int
    enterprise: int
    attention: int


class ApiView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    api_id: str
    resource_identity: ToolingResourceIdentity
    name: str
    category: str
    direction: ApiDirection
    direction_label: str
    project_name: str
    system: str
    method: str
    path: str
    operation_id: str
    version: str
    stage: ApiStage
    stage_label: str
    owner_name: str
    scope: str
    description: str
    environment: str
    revision: str
    updated_at: AwareDatetime


class ApiPage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[ApiView]
    total: int
    as_of: AwareDatetime
    metrics: ApiMetrics


class ApiRegistrationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(min_length=1, max_length=200)]
    category: Annotated[str, Field(min_length=1, max_length=64)]
    direction: ApiDirection
    project_name: Annotated[str, Field(min_length=1, max_length=200)]
    system: Annotated[str, Field(min_length=1, max_length=200)]
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: Annotated[str, Field(pattern=r"^(?:/|https?://)[A-Za-z0-9_{}:/.-]+$", max_length=500)]
    operation_id: Annotated[str, Field(min_length=1, max_length=256)]
    version: Annotated[str, Field(min_length=1, max_length=32)]
    scope: Annotated[str, Field(min_length=1, max_length=256)]
    description: Annotated[str, Field(min_length=1, max_length=2000)]
    environment: Annotated[str, Field(min_length=1, max_length=32)]


class GrantView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    grant_id: UUID
    api_id: str
    project_name: str
    consumer: str
    environment: str
    scope: str
    rpm: int
    daily_budget: str
    expires_at: date
    status: GrantStatus
    status_label: str
    applicant: str
    reviewer: str | None
    credential_ref: str | None
    reason: str


class ApiEnvironmentView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment: str
    version: str
    scope: str
    endpoint: str


class ApiErrorContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: str
    meaning: str
    handling: str


class ApiDetailView(ApiView):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environments: list[ApiEnvironmentView]
    grants: list[GrantView]
    errors: list[ApiErrorContract]


class DocField(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    type: str
    required: bool
    description: str


class ApiDocumentView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    api_id: str
    name: str
    environment: str
    method: str
    path: str
    operation_id: str
    version: str
    summary: str
    server_url: str
    security: list[str]
    request_fields: list[DocField]
    request_schema: dict[str, Any]
    request_example: dict[str, Any] | None
    response_schema: dict[str, Any] | None
    response_example: dict[str, Any] | None
    response_note: str
    errors: list[ApiErrorContract]
    last_call: CallView | None


class ContractCheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment: Annotated[str, Field(min_length=1, max_length=32)]
    body: dict[str, Any]


class ContractCheckView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ok: bool
    message: str
    details: list[str]


class ApiVersionView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    registered_at: AwareDatetime
    actor: str
    change_note: str
    status: str


class McpCapabilityView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    kind: CapabilityKind
    name: str
    title: str
    description: str
    capability_schema: Annotated[
        dict[str, Any] | None, Field(alias="schema")
    ] = None
    read_only: bool | None
    resource_uri: str | None
    mime_type: str | None
    arguments: list[str]
    content: str | None


class McpServiceView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    service_id: UUID
    name: str
    protocol_version: str
    transport: McpTransport
    transport_label: str
    endpoint: str
    command: str | None
    credential_ref: str
    scope: McpScope
    scope_label: str
    test_role: str
    supported_versions: list[str]
    status: str
    compatible: bool
    capability_counts: dict[str, int]
    revision: str
    updated_at: AwareDatetime


class McpServiceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(min_length=1, max_length=200)]
    protocol_version: Annotated[str, Field(min_length=1, max_length=32)]
    transport: McpTransport
    endpoint: Annotated[str, Field(min_length=1, max_length=500)]
    command: Annotated[str | None, Field(max_length=500)] = None
    credential_ref: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9._:/-]+$")]
    scope: McpScope
    test_role: Annotated[str, Field(min_length=1, max_length=64)]
    supported_versions: Annotated[list[str], Field(min_length=1, max_length=8)]


class McpDiscoveryView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    service_id: UUID
    protocol_version: str
    transport: McpTransport
    capabilities: list[McpCapabilityView]
    counts: dict[str, int]
    server_name: str
    server_version: str
    result_ref: str
    discovered_at: AwareDatetime


class McpCallInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool: Annotated[str, Field(min_length=1, max_length=256)]
    arguments: dict[str, Any]
    consent: bool = False


class McpCallView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    call_id: UUID
    service_id: UUID
    tool: str
    decision: Decision
    decision_reason: str
    outcome: CallOutcome
    outcome_label: str
    request: dict[str, Any]
    response: dict[str, Any] | None
    is_error: bool
    created_at: AwareDatetime


class ResourceReadView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    uri: str
    title: str
    mime_type: str
    body: dict[str, Any] | str
    version: str
    access_note: str


class InventoryQueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    store_id: Annotated[str, Field(min_length=1, max_length=64)]
    product_id: Annotated[str | None, Field(max_length=64)] = None


class ResourceReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    uri: Annotated[str, Field(min_length=1, max_length=500)]


class JsonRpcMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    jsonrpc: Literal["2.0"]
    id: str | int | None = None
    method: Annotated[str, Field(min_length=1, max_length=128)]
    params: dict[str, Any] | None = None

from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class IdentityCount(RootModel[str]):
    root: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]


class IdentityExportRequestKey(RootModel[str]):
    root: Annotated[str, Field(max_length=128, min_length=1, pattern="\\S")]


class IdentityEvidenceItem(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class IdentityEvidence(RootModel[list[IdentityEvidenceItem]]):
    root: Annotated[list[IdentityEvidenceItem], Field(min_length=1)]


class IdentityMetadata(BaseModel):
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_by: UUID
    created_at: AwareDatetime
    updated_at: AwareDatetime


class IdentitySource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_system_id: UUID
    external_id: Annotated[str, Field(max_length=256, min_length=1, pattern="\\S")]
    source_version: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    source_record_ref: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class OrganizationKind(Enum):
    GROUP = "GROUP"
    LEGAL_ENTITY = "LEGAL_ENTITY"
    REGION = "REGION"
    DEPARTMENT = "DEPARTMENT"
    STORE = "STORE"
    WAREHOUSE = "WAREHOUSE"
    FRANCHISE = "FRANCHISE"


class IdentityLifecycle(Enum):
    Pending = "Pending"
    Active = "Active"
    Disabled = "Disabled"
    Revoked = "Revoked"
    Superseded = "Superseded"


class EmploymentState(Enum):
    Active = "Active"
    Probation = "Probation"
    Departed = "Departed"
    PendingActivation = "PendingActivation"


class OrganizationDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    code: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    kind: OrganizationKind
    parent_organization_id: UUID | None
    legal_entity_id: UUID | None
    region_ref: UUID | None
    owner_id: UUID
    source: IdentitySource


class OrganizationView(IdentityMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: OrganizationDefinition
    status: IdentityLifecycle
    verification_ref: UUID | None


class IdentityMembership(BaseModel):
    model_config = ConfigDict(extra="forbid")
    membership_id: UUID
    organization_id: UUID
    position_id: UUID
    legal_entity_id: UUID | None
    store_id: UUID | None
    cost_center_id: UUID | None
    role_ids: list[UUID]
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    source: IdentitySource
    decision_ref: UUID


class AllowedClientId(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class IdentityMappingDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identity_provider_id: UUID
    external_subject: Annotated[str, Field(max_length=256, min_length=1, pattern="\\S")]
    employee_id: Annotated[str, Field(max_length=256, min_length=1, pattern="\\S")]
    display_name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    employment_state: EmploymentState
    memberships: list[IdentityMembership]
    allowed_client_ids: Annotated[list[AllowedClientId], Field(min_length=1)]
    source: IdentitySource


class IdentityMappingView(IdentityMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: IdentityMappingDefinition
    principal_id: UUID
    status: IdentityLifecycle
    authentication_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    tokens_valid_after: AwareDatetime
    verification_ref: UUID | None
    superseded_by: UUID | None


class IdentityVerifyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_record_ref: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    verification_profile_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class AuthorizationSubjectKind(Enum):
    EMPLOYEE = "EMPLOYEE"
    SERVICE = "SERVICE"
    APPLICATION = "APPLICATION"
    TEAM = "TEAM"
    ROLE = "ROLE"
    EXTERNAL = "EXTERNAL"


class AuthorizationResourceKind(Enum):
    APPLICATION = "APPLICATION"
    MODEL = "MODEL"
    TOOL = "TOOL"
    WORKFLOW = "WORKFLOW"
    SKILL = "SKILL"
    KNOWLEDGE = "KNOWLEDGE"
    FILE = "FILE"
    DATA_PRODUCT = "DATA_PRODUCT"
    BUSINESS_OBJECT = "BUSINESS_OBJECT"
    RUN = "RUN"
    EVIDENCE = "EVIDENCE"
    SCHEDULE = "SCHEDULE"
    MEMORY = "MEMORY"
    ARTIFACT = "ARTIFACT"
    USAGE = "USAGE"
    DEVICE = "DEVICE"
    CREDENTIAL = "CREDENTIAL"
    WORKSPACE = "WORKSPACE"
    ORGANIZATION = "ORGANIZATION"
    API = "API"
    ASSET_REVISION = "ASSET_REVISION"
    SERVICE_IDENTITY = "SERVICE_IDENTITY"


class Action(RootModel[str]):
    root: Annotated[str, Field(max_length=64, min_length=1)]


class AuthorizationBoundary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_kind: AuthorizationSubjectKind
    subject_id: UUID
    resource_kind: AuthorizationResourceKind
    resource_id: UUID
    resource_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    actions: Annotated[list[Action], Field(min_length=1)]
    scope_ref: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    valid_from: AwareDatetime
    expires_at: AwareDatetime
    source_permission_ref: UUID | None


class AuthorizationRoleDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    owner_id: UUID
    permission_set_ref: UUID
    separation_policy_ref: UUID
    grantable_scope_ref: UUID
    definition_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class AuthorizationRoleView(IdentityMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: AuthorizationRoleDefinition
    status: IdentityLifecycle
    decision_ref: UUID | None
    policy_version: Annotated[str | None, Field(pattern="^[1-9][0-9]*$")]


class WorkspaceMember(BaseModel):
    model_config = ConfigDict(extra="forbid")
    principal_id: UUID
    role_ids: list[UUID]
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    decision_ref: UUID


class WorkspaceDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    owner_id: UUID
    team_id: UUID
    scope_ref: UUID
    members: list[WorkspaceMember]
    sharing_policy_ref: UUID
    change_policy_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class WorkspaceView(IdentityMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: WorkspaceDefinition
    status: IdentityLifecycle
    member_count: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    verification_ref: UUID | None


class ResourceAuthorizationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    boundary: AuthorizationBoundary
    approver_id: UUID
    policy_ref: UUID
    separation_policy_ref: UUID
    replaces_grant_id: UUID | None
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class State(Enum):
    Pending = "Pending"
    Applied = "Applied"
    Failed = "Failed"
    Unknown = "Unknown"


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class Error(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class AuthorizationEffectReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consumer_ref: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    state: State
    enforced_at: AwareDatetime | None
    verification_ref: UUID | None
    audit_event_id: UUID
    error: Error | None


class Status(Enum):
    Draft = "Draft"
    Pending = "Pending"
    Approved = "Approved"
    Rejected = "Rejected"
    Revoked = "Revoked"
    Expired = "Expired"
    Superseded = "Superseded"


class VerificationState(Enum):
    NOT_RUN = "NOT_RUN"
    Pending = "Pending"
    Passed = "Passed"
    Failed = "Failed"
    Unknown = "Unknown"


class ResourceAuthorizationView(IdentityMetadata):
    model_config = ConfigDict(extra="forbid")
    grant_id: UUID
    definition: ResourceAuthorizationInput
    requested_by: UUID
    requested_at: AwareDatetime
    status: Status
    effective: bool
    policy_version: Annotated[str | None, Field(pattern="^[1-9][0-9]*$")]
    decision_ref: UUID | None
    decided_by: UUID | None
    decided_at: AwareDatetime | None
    approved_scope_ref: UUID | None
    approved_expires_at: AwareDatetime | None
    verification_state: VerificationState
    verification_ref: UUID | None
    separation_check_ref: UUID | None
    source_check_ref: UUID | None
    verification_run_id: UUID | None = None
    verification_step_id: UUID | None = None
    verification_job_id: UUID | None = None
    revocation_ref: UUID | None
    revoked_at: AwareDatetime | None
    consumer_set_snapshot_ref: UUID | None
    effect_receipts: list[AuthorizationEffectReceipt]


class CredentialReferenceDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credential_ref: UUID
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    provider_ref: UUID
    consumer_ids: Annotated[list[UUID], Field(min_length=1)]
    owner_id: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    scope_ref: UUID
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    rotation_policy_ref: UUID
    retention_policy_ref: UUID


class State1(Enum):
    Pending = "Pending"
    Verified = "Verified"
    Active = "Active"
    Retired = "Retired"
    Revoked = "Revoked"
    Unknown = "Unknown"


class CredentialVersionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version_id: UUID
    state: State1
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    revoked_at: AwareDatetime | None
    verification_ref: UUID | None
    rotation_ref: UUID | None


class State2(Enum):
    Pending = "Pending"
    Active = "Active"
    RotationPending = "RotationPending"
    Revoked = "Revoked"
    Unknown = "Unknown"


class CredentialReferenceView(IdentityMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: CredentialReferenceDefinition
    state: State2
    current_version_id: UUID | None
    pending_version_id: UUID | None
    last_rotated_at: AwareDatetime | None
    next_rotation_at: AwareDatetime | None
    verification_ref: UUID | None
    recovery_condition_ref: UUID | None
    consumer_set_snapshot_ref: UUID | None
    effect_receipts: list[AuthorizationEffectReceipt]
    versions: list[CredentialVersionView]


class CredentialRotationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    current_version_id: UUID | None
    target_version_id: UUID
    verification_task_ref: UUID
    recovery_condition_ref: UUID
    decision_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class IdentityDirectoryFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    search: Annotated[str | None, Field(max_length=4000, min_length=1, pattern="\\S")] = None
    status: IdentityLifecycle | None = None
    employment_state: EmploymentState | None = None
    organization_id: UUID | None = None
    parent_organization_id: UUID | None = None
    region_ref: UUID | None = None
    position_id: UUID | None = None
    owner_id: UUID | None = None
    consumer_id: UUID | None = None
    kind: OrganizationKind | None = None
    state: State2 | None = None
    rotation_due_before: AwareDatetime | None = None


class IdentityDirectoryExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filters: IdentityDirectoryFilter
    selected_ids: list[UUID]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    expected_scope_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class IdentityDirectoryExportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    document: OrganizationView | IdentityMappingView | WorkspaceView | CredentialReferenceView


class ResourceKind(Enum):
    organizations = "organizations"
    identity_mappings = "identity-mappings"
    workspaces = "workspaces"
    credential_references = "credential-references"


class IdentityDirectoryExportResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    export_id: UUID
    snapshot_id: UUID
    run_id: UUID
    step_id: UUID
    job_id: UUID
    scope_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    resource_kind: ResourceKind
    filters: IdentityDirectoryFilter
    selected_ids: list[UUID]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    as_of: AwareDatetime
    generated_at: AwareDatetime
    items: list[IdentityDirectoryExportItem]


class CredentialVerificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    target_version_id: UUID
    verification_task_ref: UUID
    authentication_profile_ref: UUID
    organization_scope_ref: UUID
    routing_profile_ref: UUID
    consumer_set_snapshot_ref: UUID


class OrganizationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[OrganizationView]
    next_cursor: str | None
    as_of: AwareDatetime


class IdentityMappingPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[IdentityMappingView]
    next_cursor: str | None
    as_of: AwareDatetime
    total_count: IdentityCount | None = None


class AuthorizationRolePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AuthorizationRoleView]
    next_cursor: str | None
    as_of: AwareDatetime


class WorkspacePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[WorkspaceView]
    next_cursor: str | None
    as_of: AwareDatetime


class ResourceAuthorizationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ResourceAuthorizationView]
    next_cursor: str | None
    as_of: AwareDatetime


class CredentialReferencePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CredentialReferenceView]
    next_cursor: str | None
    as_of: AwareDatetime
    total_count: IdentityCount | None = None


class IdentityMappingPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    employment_state: EmploymentState | None = None
    memberships: list[IdentityMembership] | None = None
    allowed_client_ids: Annotated[list[AllowedClientId] | None, Field(min_length=1)] = None
    source: IdentitySource | None = None


class IdentityStateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    decision_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    evidence_refs: Annotated[list[IdentityEvidenceItem], Field(min_length=1)]


class IdentityCorrectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    replacement_mapping_ref: UUID
    source_record_ref: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    decision_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    evidence_refs: Annotated[list[IdentityEvidenceItem], Field(min_length=1)]


class ServiceIdentityDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    external_subject: Annotated[str, Field(max_length=256, min_length=1, pattern="\\S")]
    identity_provider_id: UUID
    department_id: UUID
    responsible_employee_id: UUID
    cost_center_id: UUID
    budget_scope_id: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    allowed_client_ids: Annotated[list[AllowedClientId], Field(min_length=1)]
    scope_ref: UUID
    source: IdentitySource
    approval_ref: UUID


class ServiceDelegationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    initiator_id: UUID
    resource_ids: Annotated[list[UUID], Field(min_length=1)]
    actions: Annotated[list[Action], Field(min_length=1)]
    scope_ref: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    approval_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class ServiceDelegationView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delegation_id: UUID
    environment_id: UUID
    organization_id: UUID
    executor_id: UUID
    initiator_id: UUID
    initiator_authentication_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    executor_authentication_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ServiceDelegationInput
    granted_by: UUID
    granted_at: AwareDatetime
    revoked_at: AwareDatetime | None


class ServiceIdentityView(IdentityMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: ServiceIdentityDefinition
    principal_id: UUID
    status: IdentityLifecycle
    authentication_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    verification_ref: UUID | None
    delegations: list[ServiceDelegationView]


class ServiceIdentityPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ServiceIdentityView]
    next_cursor: str | None
    as_of: AwareDatetime


class DecisionDomain(Enum):
    GENERAL = "GENERAL"
    INDEPENDENT_ACCEPTANCE = "INDEPENDENT_ACCEPTANCE"
    PROFESSIONAL_DECISION = "PROFESSIONAL_DECISION"
    EXTERNAL_TRANSACTION = "EXTERNAL_TRANSACTION"


class PermissionSetEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_kind: AuthorizationResourceKind
    resource_id: UUID
    resource_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    actions: Annotated[list[Action], Field(min_length=1)]
    scope_ref: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    valid_from: AwareDatetime
    expires_at: AwareDatetime
    source_permission_ref: UUID | None


class PermissionSetDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["PERMISSION_SET"]
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    role_id: UUID
    owner_id: UUID
    grantable_scope_ref: UUID
    entries: Annotated[list[PermissionSetEntry], Field(min_length=1)]
    source_policy_ref: UUID


class SeparationRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_id: UUID
    decision_domain: DecisionDomain
    initiator_action: Annotated[str, Field(max_length=64, min_length=1)]
    decision_action: Annotated[str, Field(max_length=64, min_length=1)]
    role_ids: list[UUID]
    scope_ref: UUID
    require_distinct_principals: bool
    approved_compatibility_ref: UUID | None
    evidence_refs: Annotated[list[IdentityEvidenceItem], Field(min_length=1)]


class SeparationPolicyDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["SEPARATION_POLICY"]
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    owner_id: UUID
    scope_ref: UUID
    source_policy_ref: UUID
    rules: list[SeparationRule]


class IdentityPolicyVersionContent(RootModel[PermissionSetDefinition | SeparationPolicyDefinition]):
    root: PermissionSetDefinition | SeparationPolicyDefinition

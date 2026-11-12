from enum import Enum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AnyUrl, AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class EmptyParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StopParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, Field(max_length=2000, min_length=1)]


class SubscribeParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cursor: Annotated[str | None, Field(min_length=1)]


class Method(Enum):
    getSessionStatus = "getSessionStatus"
    requestCapture = "requestCapture"
    stopCapture = "stopCapture"
    requestDictation = "requestDictation"
    stopSpeech = "stopSpeech"
    stopInput = "stopInput"
    subscribeDeviceEvents = "subscribeDeviceEvents"


class Status(Enum):
    Accepted = "Accepted"
    Succeeded = "Succeeded"
    Rejected = "Rejected"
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


class EventType(Enum):
    session_changed = "session.changed"
    grant_revoked = "grant.revoked"
    capture_updated = "capture.updated"
    speech_updated = "speech.updated"
    input_stopped = "input.stopped"
    command_updated = "command.updated"


class Status1(Enum):
    Authenticated = "Authenticated"
    Locked = "Locked"
    SignedOut = "SignedOut"
    Revoked = "Revoked"


class StoppedCapability(Enum):
    capture = "capture"
    speech = "speech"
    input = "input"


class CloudDeliveryState(Enum):
    Pending = "Pending"
    Delivered = "Delivered"
    Failed = "Failed"


class CaptureParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context_grant_id: UUID
    target_ref: UUID


class NativeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol_version: Literal["1.0.0"]
    message_id: UUID
    device_session_id: UUID
    action_id: UUID
    deadline: AwareDatetime
    method: Method
    parameters: EmptyParameters | CaptureParameters | StopParameters | SubscribeParameters


class Error(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class NativeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol_version: Literal["1.0.0"]
    message_id: UUID
    device_session_id: UUID
    action_id: UUID
    deadline: AwareDatetime
    status: Status
    result_schema_ref: AnyUrl | None
    result_ref: Annotated[str | None, Field(min_length=1)]
    error: Error | None


class NativeEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol_version: Literal["1.0.0"]
    message_id: UUID
    device_session_id: UUID
    action_id: UUID
    deadline: AwareDatetime
    event_type: EventType
    sequence: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    cursor: Annotated[str, Field(min_length=1)]
    result_schema_ref: AnyUrl
    result_ref: Annotated[str, Field(min_length=1)]


class SessionStatusResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_session_id: UUID
    principal_id: UUID | None
    os_session_id: Annotated[str, Field(min_length=1)]
    status: Status1
    certification_ref: UUID | None
    lease_id: UUID | None


class ResourceVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class CaptureResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context_grant_id: UUID
    target_ref: UUID
    resource_versions: Annotated[list[ResourceVersion], Field(min_length=1)]


class DictationDraftResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    target_ref: UUID
    content_ref: Annotated[str, Field(min_length=1)]
    confirmed: Literal[False]


class SubscriptionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subscription_id: UUID
    cursor: Annotated[str, Field(min_length=1)]


class LocalStopResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_session_id: UUID
    action_id: UUID
    stopped_capabilities: Annotated[list[StoppedCapability], Field(min_length=1)]
    stopped_at: AwareDatetime
    cloud_delivery_state: CloudDeliveryState


class ExecutionLease(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    environment_id: UUID
    organization_id: UUID
    principal_id: UUID
    device_session_id: UUID
    os_session_id: Annotated[str, Field(min_length=1)]
    action_id: UUID
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    target_ref: UUID
    definition_version: UUID
    fence: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    revoked_at: AwareDatetime | None


class DeviceCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol_version: Literal["1.0.0"]
    message_id: UUID
    device_session_id: UUID
    action_id: UUID
    deadline: AwareDatetime
    run_id: UUID
    step_id: UUID
    lease_id: UUID
    definition_version: UUID
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    parameters: dict[str, Any]


class FleetEvidenceItem(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class FleetMetadata(BaseModel):
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_by: UUID
    created_at: AwareDatetime


class EndpointCombination(BaseModel):
    model_config = ConfigDict(extra="forbid")
    os_name: Annotated[str, Field(max_length=4000, min_length=1)]
    os_version: Annotated[str, Field(max_length=4000, min_length=1)]
    architecture: Annotated[str, Field(max_length=4000, min_length=1)]
    client_version: Annotated[str, Field(max_length=4000, min_length=1)]
    extension_version: Annotated[str | None, Field(min_length=1)]
    executor_version: Annotated[str | None, Field(min_length=1)]
    browser_name: Annotated[str | None, Field(min_length=1)]
    browser_version: Annotated[str | None, Field(min_length=1)]
    vdi_ref: UUID | None
    multi_display_ref: UUID
    scaling_ref: UUID
    input_method_ref: UUID
    network_profile_ref: UUID
    endpoint_protection_ref: UUID
    shared_session_policy_ref: UUID
    target_system_version_ref: UUID | None


class EndpointCapability(Enum):
    GLOBAL_ENTRY = "GLOBAL_ENTRY"
    CONTENT_GUIDANCE = "CONTENT_GUIDANCE"
    DICTATION_INPUT = "DICTATION_INPUT"
    AUTOMATIC_ACTION = "AUTOMATIC_ACTION"


class Decision(Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NEED_EVIDENCE = "NEED_EVIDENCE"


class EndpointCertificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    combination: EndpointCombination
    capability: EndpointCapability
    decision: Decision
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    evidence_refs: Annotated[list[FleetEvidenceItem], Field(min_length=1)]
    test_environment_ref: UUID


class State(Enum):
    Passed = "Passed"
    Failed = "Failed"
    NOT_RUN = "NOT_RUN"


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class EndpointCertification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    certification_id: UUID
    resource_id: UUID
    combination: EndpointCombination
    capability: EndpointCapability
    state: State
    test_environment_ref: UUID
    evidence_refs: list[EvidenceRef]
    checked_by: UUID | None
    checked_at: AwareDatetime | None


class EndpointCertificationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[EndpointCertification]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class State1(Enum):
    Pending = "Pending"
    Installed = "Installed"
    Verified = "Verified"
    Failed = "Failed"
    Unknown = "Unknown"


class State2(Enum):
    Pending = "Pending"
    Running = "Running"
    Partial = "Partial"
    Verified = "Verified"
    Failed = "Failed"
    Unknown = "Unknown"


class ClientDeploymentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deployment_id: UUID
    release_id: UUID
    device_set_snapshot_ref: UUID
    run_id: UUID
    job_id: UUID
    state: State2
    receipt_set_ref: UUID | None
    remaining_device_set_ref: UUID | None


class Decision1(Enum):
    UNREVIEWED = "UNREVIEWED"
    FOLLOW_UP = "FOLLOW_UP"
    CHECKED = "CHECKED"


class DesktopSessionReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    decision: Decision1
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    evidence_refs: Annotated[list[FleetEvidenceItem], Field(min_length=1)]


class DeviceEnrollmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_ref: UUID
    device_key_ref: UUID
    attestation_ref: UUID
    management_policy_ref: UUID
    combination: EndpointCombination
    scope_ref: UUID


class FleetRevokeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    scope_ref: UUID
    policy_ref: UUID


class FleetReconcileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    original_request_ref: UUID
    evidence_refs: Annotated[list[FleetEvidenceItem], Field(min_length=1)]


class TrustState(Enum):
    Pending = "Pending"
    Trusted = "Trusted"
    Revoked = "Revoked"
    Retired = "Retired"


class ConnectionState(Enum):
    Online = "Online"
    Offline = "Offline"
    Unknown = "Unknown"


class RevocationDeliveryState(Enum):
    NotRequested = "NotRequested"
    Pending = "Pending"
    Delivered = "Delivered"
    Failed = "Failed"
    Unknown = "Unknown"


class DeviceView(FleetMetadata):
    model_config = ConfigDict(extra="forbid")
    asset_ref: UUID
    device_key_ref: UUID
    management_policy_ref: UUID
    combination: EndpointCombination
    scope_ref: UUID
    trust_state: TrustState
    connection_state: ConnectionState
    certification_refs: list[UUID]
    current_session_id: UUID | None
    revocation_request_ref: UUID | None
    revocation_delivery_state: RevocationDeliveryState
    cleanup_receipt_ref: UUID | None


class DesktopSessionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: UUID
    os_session_id: Annotated[str, Field(max_length=4000, min_length=1)]
    attestation_ref: UUID
    target_account_ref: UUID | None
    scope_ref: UUID


class State3(Enum):
    Authenticated = "Authenticated"
    Locked = "Locked"
    SignedOut = "SignedOut"
    Revoked = "Revoked"


class Outcome(Enum):
    Active = "Active"
    Ended = "Ended"
    DraftSaved = "DraftSaved"
    Interrupted = "Interrupted"


class ReviewState(Enum):
    UNREVIEWED = "UNREVIEWED"
    FOLLOW_UP = "FOLLOW_UP"
    CHECKED = "CHECKED"


class DraftState(Enum):
    NONE = "NONE"
    SAVED = "SAVED"
    INSERTED = "INSERTED"
    REJECTED = "REJECTED"


class DesktopSessionView(FleetMetadata):
    model_config = ConfigDict(extra="forbid")
    device_id: UUID
    principal_id: UUID
    os_session_id: Annotated[str, Field(max_length=4000, min_length=1)]
    target_account_ref: UUID | None
    scope_ref: UUID
    state: State3
    started_at: AwareDatetime
    ended_at: AwareDatetime | None
    run_ids: list[UUID]
    review_ref: UUID | None
    retention_policy_id: UUID
    target_application_ref: UUID | None = None
    outcome: Outcome | None = None
    review_state: ReviewState | None = None
    draft_state: DraftState | None = None
    question_ref: Annotated[str | None, Field(min_length=1)] = None
    guidance_timeline_ref: Annotated[str | None, Field(min_length=1)] = None
    draft_snapshot_ref: Annotated[str | None, Field(min_length=1)] = None


class ClientReleaseDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_version: Annotated[str, Field(max_length=4000, min_length=1)]
    protocol_version: Literal["1.0.0"]
    package_ref: UUID
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    signature_ref: UUID
    signing_identity_ref: UUID
    compatibility_manifest_ref: UUID
    upgrade_policy_ref: UUID
    recovery_package_ref: UUID | None
    retention_policy_id: UUID


class ClientDeployInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    release_id: UUID
    device_set_snapshot_ref: UUID
    scope_ref: UUID
    schedule_at: AwareDatetime
    owner_id: UUID
    approval_ref: UUID
    safe_stop_policy_ref: UUID


class State4(Enum):
    Registered = "Registered"
    Verified = "Verified"
    Available = "Available"
    Revoked = "Revoked"


class ClientReleaseView(FleetMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: ClientReleaseDefinition
    state: State4
    signature_verification_ref: UUID | None
    certification_refs: list[UUID]
    deployment_refs: list[UUID]


class Type(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class State5(Enum):
    Active = "Active"
    Expired = "Expired"
    Revoked = "Revoked"


class State6(Enum):
    Prepared = "Prepared"
    Dispatching = "Dispatching"
    Accepted = "Accepted"
    Verified = "Verified"
    Rejected = "Rejected"
    Unknown = "Unknown"
    NotExecuted = "NotExecuted"


class CloudDeliveryState1(Enum):
    Pending = "Pending"
    Delivered = "Delivered"
    Failed = "Failed"
    Unknown = "Unknown"


class DeviceActionView(FleetMetadata):
    model_config = ConfigDict(extra="forbid")
    action_id: UUID
    run_id: UUID
    step_id: UUID
    device_session_id: UUID
    lease_id: UUID
    definition_version: UUID
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    command_ref: UUID
    state: State6
    result_ref: Annotated[str | None, Field(min_length=1)]
    source_receipt_ref: UUID | None
    stop_request_ref: UUID | None
    local_stop_receipt_ref: UUID | None
    cloud_delivery_state: CloudDeliveryState1


class DevicePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[DeviceView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class DesktopSessionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[DesktopSessionView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ClientReleasePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ClientReleaseView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class DeviceActionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[DeviceActionView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class Field1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class InstallReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receipt_id: UUID
    deployment_id: UUID
    device_id: UUID
    release_id: UUID
    package_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    state: State1
    signature_verification_ref: UUID | None
    safe_stop_receipt_ref: UUID | None
    installed_combination: EndpointCombination | None
    capability_verification_ref: UUID | None
    received_at: AwareDatetime | None
    error: Field1 | None


class InstallReceiptPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[InstallReceipt]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ContextGrantView(FleetMetadata):
    model_config = ConfigDict(extra="forbid")
    device_session_id: UUID
    principal_id: UUID
    types: Annotated[list[Type], Field(min_length=1)]
    targets: Annotated[list[UUID], Field(min_length=1)]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    expires_at: AwareDatetime
    scope_ref: UUID
    processing_region_ref: UUID
    retention_policy_id: UUID
    state: State5
    revocation_ref: UUID | None
    capture_stopped_receipt_ref: UUID | None


class ContextGrantPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ContextGrantView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ExecutionLeasePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ExecutionLease]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime

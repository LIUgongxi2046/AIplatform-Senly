// 原生线格式由native.schema.json维护，运行时继续执行完整Schema校验。
export type EmptyParameters = Record<string, never>;
export interface CaptureParameters {
  context_grant_id: string;
  target_ref: string;
}
export interface StopParameters {
  reason: string;
}
export interface SubscribeParameters {
  cursor: string | null;
}
export interface NativeRequest {
  protocol_version: "1.0.0";
  message_id: string;
  device_session_id: string;
  action_id: string;
  deadline: string;
  method:
    | "getSessionStatus"
    | "requestCapture"
    | "stopCapture"
    | "requestDictation"
    | "stopSpeech"
    | "stopInput"
    | "subscribeDeviceEvents";
  parameters:
    | EmptyParameters
    | CaptureParameters
    | StopParameters
    | SubscribeParameters;
}
export interface NativeResponse {
  protocol_version: "1.0.0";
  message_id: string;
  device_session_id: string;
  action_id: string;
  deadline: string;
  status: "Accepted" | "Succeeded" | "Rejected" | "Failed" | "Unknown";
  result_schema_ref: string | null;
  result_ref: string | null;
  error: null | {
    code: string;
    request_id: string;
    message: string;
    recovery_action:
      | "REAUTHENTICATE"
      | "READ_CURRENT"
      | "REVISE_INPUT"
      | "REQUEST_ACCESS"
      | "RECONCILE_ORIGINAL"
      | "CONTACT_OWNER"
      | "RESUME_STREAM";
    retryable: false;
    related_refs: string[];
  };
}
export interface NativeEvent {
  protocol_version: "1.0.0";
  message_id: string;
  device_session_id: string;
  action_id: string;
  deadline: string;
  event_type:
    | "session.changed"
    | "grant.revoked"
    | "capture.updated"
    | "speech.updated"
    | "input.stopped"
    | "command.updated";
  sequence: string;
  cursor: string;
  result_schema_ref: string;
  result_ref: string;
}
export interface SessionStatusResult {
  device_session_id: string;
  principal_id: string | null;
  os_session_id: string;
  status: "Authenticated" | "Locked" | "SignedOut" | "Revoked";
  certification_ref: string | null;
  lease_id: string | null;
}
export interface CaptureResult {
  context_grant_id: string;
  target_ref: string;
  resource_versions: [
    { resource_id: string; version: string },
    ...{ resource_id: string; version: string }[],
  ];
}
export interface DictationDraftResult {
  draft_id: string;
  version: string;
  target_ref: string;
  content_ref: string;
  confirmed: false;
}
export interface SubscriptionResult {
  subscription_id: string;
  cursor: string;
}
export interface LocalStopResult {
  device_session_id: string;
  action_id: string;
  stopped_capabilities: [
    "capture" | "speech" | "input",
    ...("capture" | "speech" | "input")[],
  ];
  stopped_at: string;
  cloud_delivery_state: "Pending" | "Delivered" | "Failed";
}
export interface ExecutionLease {
  lease_id: string;
  version: string;
  environment_id: string;
  organization_id: string;
  principal_id: string;
  device_session_id: string;
  os_session_id: string;
  action_id: string;
  parameter_hash: string;
  target_ref: string;
  definition_version: string;
  fence: string;
  issued_at: string;
  expires_at: string;
  revoked_at: string | null;
}
export interface DeviceCommand {
  protocol_version: "1.0.0";
  message_id: string;
  device_session_id: string;
  action_id: string;
  deadline: string;
  run_id: string;
  step_id: string;
  lease_id: string;
  definition_version: string;
  parameter_hash: string;
  parameters: { [k: string]: unknown };
}

export type FleetId = string;
export type FleetOptionalId = string | null;
export type FleetText = string;
export type FleetTime = string;
export type FleetVersion = string;
export type FleetEvidence = [string, ...string[]];
export type EndpointCapability =
  | "GLOBAL_ENTRY"
  | "CONTENT_GUIDANCE"
  | "DICTATION_INPUT"
  | "AUTOMATIC_ACTION";
export type EndpointCertification = {
  certification_id: FleetId;
  resource_id: FleetId;
  combination: EndpointCombination;
  capability: EndpointCapability;
  state: "Passed" | "Failed" | "NOT_RUN";
  test_environment_ref: FleetId;
  evidence_refs: string[];
  checked_by: FleetOptionalId;
  checked_at: string | null;
};
export type InstallReceipt = {
  receipt_id: FleetId;
  deployment_id: FleetId;
  device_id: FleetId;
  release_id: FleetId;
  package_checksum: string;
  state: "Pending" | "Installed" | "Verified" | "Failed" | "Unknown";
  signature_verification_ref: FleetOptionalId;
  safe_stop_receipt_ref: FleetOptionalId;
  installed_combination: null | EndpointCombination;
  capability_verification_ref: FleetOptionalId;
  received_at: string | null;
  error: null | {
    code: string;
    request_id: string;
    message: string;
    recovery_action:
      | "REAUTHENTICATE"
      | "READ_CURRENT"
      | "REVISE_INPUT"
      | "REQUEST_ACCESS"
      | "RECONCILE_ORIGINAL"
      | "CONTACT_OWNER"
      | "RESUME_STREAM";
    retryable: false;
    related_refs: string[];
  };
};
export type DeviceView = FleetMetadata & {
  asset_ref: FleetId;
  device_key_ref: FleetId;
  management_policy_ref: FleetId;
  combination: EndpointCombination;
  scope_ref: FleetId;
  trust_state: "Pending" | "Trusted" | "Revoked" | "Retired";
  connection_state: "Online" | "Offline" | "Unknown";
  certification_refs: FleetId[];
  current_session_id: FleetOptionalId;
  revocation_request_ref: FleetOptionalId;
  revocation_delivery_state:
    | "NotRequested"
    | "Pending"
    | "Delivered"
    | "Failed"
    | "Unknown";
  cleanup_receipt_ref: FleetOptionalId;
  [k: string]: unknown;
};
export type DesktopSessionView = FleetMetadata & {
  device_id: FleetId;
  principal_id: FleetId;
  os_session_id: FleetText;
  target_account_ref: FleetOptionalId;
  scope_ref: FleetId;
  state: "Authenticated" | "Locked" | "SignedOut" | "Revoked";
  started_at: FleetTime;
  ended_at: string | null;
  run_ids: FleetId[];
  review_ref: FleetOptionalId;
  retention_policy_id: FleetId;
  target_application_ref?: FleetOptionalId;
  outcome?: ("Active" | "Ended" | "DraftSaved" | "Interrupted") | null;
  review_state?: ("UNREVIEWED" | "FOLLOW_UP" | "CHECKED") | null;
  draft_state?: ("NONE" | "SAVED" | "INSERTED" | "REJECTED") | null;
  question_ref?: string | null;
  guidance_timeline_ref?: string | null;
  draft_snapshot_ref?: string | null;
  [k: string]: unknown;
};
export type ClientReleaseView = FleetMetadata & {
  definition: ClientReleaseDefinition;
  state: "Registered" | "Verified" | "Available" | "Revoked";
  signature_verification_ref: FleetOptionalId;
  certification_refs: FleetId[];
  deployment_refs: FleetId[];
  [k: string]: unknown;
};
export type ContextGrantView = FleetMetadata & {
  device_session_id: string;
  principal_id: FleetId;
  types: [string, ...string[]];
  targets: [string, ...string[]];
  purpose: string;
  expires_at: string;
  scope_ref: FleetId;
  processing_region_ref: FleetId;
  retention_policy_id: FleetId;
  state: "Active" | "Expired" | "Revoked";
  revocation_ref: FleetOptionalId;
  capture_stopped_receipt_ref: FleetOptionalId;
  [k: string]: unknown;
};
export type DeviceActionView = FleetMetadata & {
  action_id: FleetId;
  run_id: FleetId;
  step_id: FleetId;
  device_session_id: FleetId;
  lease_id: FleetId;
  definition_version: FleetId;
  parameter_hash: string;
  command_ref: FleetId;
  state:
    | "Prepared"
    | "Dispatching"
    | "Accepted"
    | "Verified"
    | "Rejected"
    | "Unknown"
    | "NotExecuted";
  result_ref: string | null;
  source_receipt_ref: FleetOptionalId;
  stop_request_ref: FleetOptionalId;
  local_stop_receipt_ref: FleetOptionalId;
  cloud_delivery_state: "Pending" | "Delivered" | "Failed" | "Unknown";
  [k: string]: unknown;
};
export interface FleetMetadata {
  environment_id: FleetId;
  organization_id: FleetId;
  resource_id: FleetId;
  version: FleetVersion;
  created_by: FleetId;
  created_at: FleetTime;
  [k: string]: unknown;
}
export interface EndpointCombination {
  os_name: FleetText;
  os_version: FleetText;
  architecture: FleetText;
  client_version: FleetText;
  extension_version: string | null;
  executor_version: string | null;
  browser_name: string | null;
  browser_version: string | null;
  vdi_ref: FleetOptionalId;
  multi_display_ref: FleetId;
  scaling_ref: FleetId;
  input_method_ref: FleetId;
  network_profile_ref: FleetId;
  endpoint_protection_ref: FleetId;
  shared_session_policy_ref: FleetId;
  target_system_version_ref: FleetOptionalId;
}
export interface EndpointCertificationInput {
  expected_version: FleetVersion;
  combination: EndpointCombination;
  capability: EndpointCapability;
  decision: "PASS" | "FAIL" | "NEED_EVIDENCE";
  reason: FleetText;
  evidence_refs: FleetEvidence;
  test_environment_ref: FleetId;
}
export interface EndpointCertificationPage {
  items: EndpointCertification[];
  next_cursor: string | null;
  as_of: FleetTime;
}
export interface InstallReceiptPage {
  items: InstallReceipt[];
  next_cursor: string | null;
  as_of: FleetTime;
}
export interface ClientDeploymentResult {
  deployment_id: FleetId;
  release_id: FleetId;
  device_set_snapshot_ref: FleetId;
  run_id: FleetId;
  job_id: FleetId;
  state: "Pending" | "Running" | "Partial" | "Verified" | "Failed" | "Unknown";
  receipt_set_ref: FleetOptionalId;
  remaining_device_set_ref: FleetOptionalId;
}
export interface DesktopSessionReviewInput {
  expected_version: FleetVersion;
  decision: "UNREVIEWED" | "FOLLOW_UP" | "CHECKED";
  reason: FleetText;
  evidence_refs: FleetEvidence;
}
export interface DeviceEnrollmentInput {
  asset_ref: FleetId;
  device_key_ref: FleetId;
  attestation_ref: FleetId;
  management_policy_ref: FleetId;
  combination: EndpointCombination;
  scope_ref: FleetId;
}
export interface FleetRevokeInput {
  expected_version: FleetVersion;
  reason: FleetText;
  scope_ref: FleetId;
  policy_ref: FleetId;
}
export interface FleetReconcileInput {
  expected_version: FleetVersion;
  original_request_ref: FleetId;
  evidence_refs: FleetEvidence;
}
export interface DesktopSessionCreateInput {
  device_id: FleetId;
  os_session_id: FleetText;
  attestation_ref: FleetId;
  target_account_ref: FleetOptionalId;
  scope_ref: FleetId;
}
export interface ClientReleaseDefinition {
  client_version: FleetText;
  protocol_version: "1.0.0";
  package_ref: FleetId;
  checksum: string;
  signature_ref: FleetId;
  signing_identity_ref: FleetId;
  compatibility_manifest_ref: FleetId;
  upgrade_policy_ref: FleetId;
  recovery_package_ref: FleetOptionalId;
  retention_policy_id: FleetId;
}
export interface ClientDeployInput {
  expected_version: FleetVersion;
  release_id: FleetId;
  device_set_snapshot_ref: FleetId;
  scope_ref: FleetId;
  schedule_at: FleetTime;
  owner_id: FleetId;
  approval_ref: FleetId;
  safe_stop_policy_ref: FleetId;
}
export interface DevicePage {
  items: DeviceView[];
  next_cursor: string | null;
  as_of: FleetTime;
}
export interface DesktopSessionPage {
  items: DesktopSessionView[];
  next_cursor: string | null;
  as_of: FleetTime;
}
export interface ClientReleasePage {
  items: ClientReleaseView[];
  next_cursor: string | null;
  as_of: FleetTime;
}
export interface ContextGrantPage {
  items: ContextGrantView[];
  next_cursor: string | null;
  as_of: FleetTime;
}
export interface ExecutionLeasePage {
  items: ExecutionLease[];
  next_cursor: string | null;
  as_of: FleetTime;
}
export interface DeviceActionPage {
  items: DeviceActionView[];
  next_cursor: string | null;
  as_of: FleetTime;
}

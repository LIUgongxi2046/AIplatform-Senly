import type {
  ArtifactView,
  NotificationView,
  RunView,
  StepView,
  TriggerView,
  WaitView,
} from "../../apps/web/src/features/runtime/api";

export const environment_id = "00000000-0000-4000-8000-000000000005";
export const organization_id = "00000000-0000-4000-8000-000000000002";
export const principal_id = "00000000-0000-4000-8000-000000000001";
export const run_id = "00000000-0000-4000-8000-000000000010";
export const step_id = "00000000-0000-4000-8000-000000000020";
export const wait_id = "00000000-0000-4000-8000-000000000030";
export const result_ref = "00000000-0000-4000-8000-000000000040";
export const manifest_id = "00000000-0000-4000-8000-000000000050";
export const application_id = "00000000-0000-4000-8000-000000000060";

export function runView(changes: Partial<RunView> = {}): RunView {
  return {
    run_id,
    environment_id,
    organization_id,
    initiator_id: principal_id,
    manifest_id,
    version: "3",
    resumed_from_run_id: null,
    execution_state: "Running",
    business_state: {
      authority: "NOT_APPLICABLE",
      object_id: null,
      state: null,
      version: null,
      evidence_refs: [],
      not_applicable_reason: "SIMULATED运行目标没有源交易",
    },
    metering_state: "Pending",
    audit_state: "Pending",
    snapshot_sequence: "2",
    cursor: "SIMULATED-cursor",
    created_at: "2026-11-17T02:00:00Z",
    deadline_at: "2026-11-17T03:00:00Z",
    ...changes,
  };
}

export function snapshot(run: RunView = runView()) {
  return {
    run,
    resources: [
      {
        object_id: step_id,
        resource_type: "step",
        version: "2",
        result_ref,
      },
    ],
  };
}

export function stepView(changes: Partial<StepView> = {}): StepView {
  return {
    environment_id,
    organization_id,
    run_id,
    step_id,
    node_key: "compute",
    activation_no: 0,
    status: "Succeeded",
    version: "2",
    queue: "runtime-compute",
    dependencies: [],
    result_ref,
    started_at: "2026-11-17T02:00:01Z",
    finished_at: "2026-11-17T02:00:02Z",
    error: null,
    blockers: [],
    occurred_at: "2026-11-17T02:00:02Z",
    ...changes,
  };
}

export function waitView(changes: Partial<WaitView> = {}): WaitView {
  return {
    wait_id,
    run_id,
    step_id,
    kind: "HUMAN",
    status: "Pending",
    version: "1",
    object_id: "00000000-0000-4000-8000-000000000070",
    object_version: "1",
    parameter_hash: "a".repeat(64),
    question: "SIMULATED人工复核",
    responsible_principal_id: principal_id,
    responsible_role: "运营主管",
    expires_at: "2026-11-17T03:00:00Z",
    resolved_at: null,
    decision_ref: null,
    created_at: "2026-11-17T02:00:00Z",
    run_state: "WaitingHuman",
    purpose: "SIMULATED运行核查",
    ...changes,
  };
}

export function artifactView(
  changes: Partial<ArtifactView> = {},
): ArtifactView {
  return {
    result_ref,
    run_id,
    resource_type: "step",
    object_id: step_id,
    version: "2",
    schema_id: "urn:senly:lld:runtime:1.0.0#/$defs/StepResult",
    schema_version: "1.0.0",
    created_at: "2026-11-17T02:00:02Z",
    label: "步骤结果",
    ...changes,
  };
}

export function notificationView(
  changes: Partial<NotificationView> = {},
): NotificationView {
  return {
    kind: "NOTIFICATION",
    resource_id: "00000000-0000-4000-8000-000000000070",
    environment_id,
    organization_id,
    version: "1",
    revision: "1",
    owner_id: principal_id,
    created_by: principal_id,
    created_at: "2026-11-17T02:00:00Z",
    updated_at: "2026-11-17T02:00:00Z",
    receiver_id: principal_id,
    event_id: "00000000-0000-4000-8000-000000000071",
    source_ref: "00000000-0000-4000-8000-000000000071",
    source_kind: "WAIT",
    source_resource_id: wait_id,
    source_version: "1",
    source_run_id: run_id,
    source_occurred_at: "2026-11-17T02:00:00Z",
    title: "SIMULATED人工复核",
    event_type: "HUMAN_REQUIRED",
    settings_id: "00000000-0000-4000-8000-000000000072",
    settings_revision: "1",
    deduplication_hash: "1".repeat(64),
    channel: "WORKBENCH",
    dispatch_state: "Enabled",
    delivery_status: "Pending",
    receipt_ref: null,
    send_after: null,
    sent_at: null,
    delivered_at: null,
    presentation: "FULL",
    content_ref: "urn:senly:simulation:notification:1",
    read_state: "UNREAD",
    read_receipt_ref: null,
    read_at: null,
    read_by: null,
    error: null,
    ...changes,
  };
}

export function triggerView(changes: Partial<TriggerView> = {}): TriggerView {
  return {
    application_id,
    node_key: "trigger-schedule",
    queue: "trigger",
    dependencies: [],
    source_run_id: run_id,
    discovered_at: "2026-11-17T02:00:00Z",
    enabled: true,
    schedule: null,
    ...changes,
  };
}

export function technical(run: RunView = runView()) {
  return {
    run,
    application_id,
    steps: [stepView()],
    waits: [waitView()],
    results: [artifactView()],
    events: [
      {
        schema_version: "1.0.0",
        event_id: "00000000-0000-4000-8000-000000000080",
        event_type: "step.updated",
        run_id,
        environment_id,
        organization_id,
        sequence: "1",
        cursor: "SIMULATED-event-cursor",
        aggregate_version: "2",
        occurred_at: "2026-11-17T02:00:02Z",
        data: {
          kind: "resource_changed",
          object_id: step_id,
          resource_type: "step",
          version: "2",
          result_ref,
        },
      },
    ],
    admission: {
      input_schema_ref: "urn:senly:simulation:runtime-input:1.0.0",
      completion_rule_ref: "SIMULATED-goal-v1",
      project_id: null,
      nodes: [
        {
          node_key: "compute",
          dependencies: [],
          queue: "runtime-compute",
          complete_when_wait_resolved: false,
        },
      ],
    },
    input: { text: "SIMULATED输入", resource_ids: [], variables: {} },
    as_of: "2026-11-17T02:00:03Z",
  };
}

export function statusCheck(run: RunView = runView()) {
  return {
    run,
    checks: [
      {
        name: "运行状态",
        state: run.execution_state,
        evidence_ref: run.run_id + ":version:" + run.version,
        detail: "Run版本与事件水位固定于当前快照",
      },
      {
        name: "业务状态",
        state: "NOT_APPLICABLE",
        evidence_ref: null,
        detail: "SIMULATED运行目标没有源交易",
      },
      {
        name: "计量状态",
        state: "Pending",
        evidence_ref: null,
        detail: "当前快照尚无计量回执",
      },
      {
        name: "审计状态",
        state: "Pending",
        evidence_ref: null,
        detail: "当前快照尚无审计证据",
      },
    ],
    checked_at: "2026-11-17T02:00:03Z",
  };
}

export function summary(run: RunView = runView()) {
  return {
    total: 1,
    states: { Running: 1 },
    pending_waits: 1,
    recent_runs: [run],
    as_of: "2026-11-17T02:00:03Z",
  };
}

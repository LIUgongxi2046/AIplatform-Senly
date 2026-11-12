import assert from "node:assert/strict";
import test from "node:test";
import {
  RunStream,
  rebuildSnapshot,
} from "../../apps/web/src/lib/run-stream.ts";
import { ApiClient } from "../../apps/web/src/lib/api.ts";
import { sharedValidator, checked } from "../../apps/web/src/lib/schema.ts";
import type { RunView, StreamEvent } from "@senly/contracts";

const ids = [
  "00000000-0000-4000-8000-000000000001",
  "00000000-0000-4000-8000-000000000002",
  "00000000-0000-4000-8000-000000000003",
  "00000000-0000-4000-8000-000000000004",
  "00000000-0000-4000-8000-000000000005",
];
const context = {
  principal_id: ids[0]!,
  environment_id: ids[1]!,
  organization_id: ids[2]!,
  policy_version: "1",
  screen_id: "R02",
  object_id: ids[3]!,
  object_version: null,
  session_id: null,
  request_epoch: 1,
};
const run: RunView = {
  run_id: ids[3]!,
  environment_id: ids[1]!,
  organization_id: ids[2]!,
  initiator_id: ids[0]!,
  manifest_id: ids[4]!,
  version: "9007199254740993",
  execution_state: "WaitingHuman",
  business_state: {
    authority: "NOT_APPLICABLE",
    object_id: null,
    state: null,
    version: null,
    evidence_refs: [],
    not_applicable_reason: "SIMULATED共用组件验证",
  },
  metering_state: "Unknown",
  audit_state: "Pending",
  snapshot_sequence: "9007199254740993",
  cursor: "opaque-server-cursor",
  created_at: "2026-11-11T00:00:00Z",
  deadline_at: "2026-11-12T00:00:00Z",
};

test("AC-C05 Given SIMULATED快照 When 资源读取未完成 Then 保持原投影", async () => {
  const signal = new AbortController().signal;
  const snapshot = { run, resources: [] };
  const projection = await rebuildSnapshot(
    snapshot,
    context,
    run.run_id,
    async () => {
      throw new Error("不应读取资源");
    },
    signal,
  );
  assert.equal(projection.cursor, run.cursor);
  assert.equal(projection.run.metering_state, "Unknown");
  await assert.rejects(
    rebuildSnapshot(
      { run: { ...run, organization_id: ids[4]! }, resources: [] },
      context,
      run.run_id,
      async () => {
        throw new Error("不应读取资源");
      },
      signal,
    ),
    /范围/,
  );
});

test("AC-C05 Given SIMULATED流 When 接收重复与缺口 Then 去重且保留原cursor", async () => {
  const stream = new RunStream(
    new ApiClient(() => ""),
    context,
    run.run_id,
    async () => {
      throw new Error("不应读取资源");
    },
    () => {},
    () => {},
  );
  stream.projection = {
    run,
    resources: new Map(),
    sequence: run.snapshot_sequence,
    cursor: run.cursor,
    aggregate_version: run.version,
  };
  const event: StreamEvent = {
    schema_version: "1.0.0",
    event_id: ids[4]!,
    event_type: "run.state_changed",
    run_id: run.run_id,
    environment_id: run.environment_id,
    organization_id: run.organization_id,
    sequence: "9007199254740994",
    cursor: "second-opaque-cursor",
    aggregate_version: run.version,
    occurred_at: run.created_at,
    data: {
      kind: "snapshot",
      run: {
        ...run,
        execution_state: "Running",
        snapshot_sequence: "9007199254740994",
        cursor: "second-opaque-cursor",
      },
    },
  };
  assert.equal(await stream.apply(event), "applied");
  assert.equal(await stream.apply(event), "duplicate");
  assert.equal(
    await stream.apply({
      ...event,
      event_id: ids[0]!,
      sequence: "9007199254740996",
    }),
    "gap",
  );
  assert.equal(stream.projection.cursor, "second-opaque-cursor");
  assert.equal(stream.projection.run.execution_state, "Running");
  await assert.rejects(
    stream.apply({ ...event, organization_id: ids[4]! }),
    /范围/,
  );
});

test("AC-C05 Given 错误事件Schema When 读取 Then 明确拒绝", () => {
  assert.throws(
    () =>
      checked(sharedValidator("StreamEvent"), {
        event_type: "message.delta",
        data: { kind: "snapshot", run },
      }),
    /Schema/,
  );
  assert.throws(
    () =>
      checked(sharedValidator("MessageResult"), {
        schema_version: "1.0.0",
        message_id: ids[4],
        status: "Completed",
        content_ref: "content",
        reference_ids: [],
        verified: false,
        summary: null,
        next_part_index: 0,
      }),
    /Schema/,
  );
});

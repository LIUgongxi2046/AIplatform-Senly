import assert from "node:assert/strict";
import test from "node:test";
import type { TestContext } from "node:test";
import { createServer } from "node:http";
import { JSDOM } from "jsdom";
import type { RunView, StreamEvent } from "@senly/contracts";
import type { StepResult } from "@senly/contracts/runtime";
import { ApiClient } from "../../apps/web/src/lib/api.ts";
import { RunStream } from "../../apps/web/src/lib/run-stream.ts";
import { createResourceReader } from "../../apps/web/src/lib/resource-reader.ts";

type StepStatus = StepResult["status"];
type StepField =
  | "environment_id"
  | "organization_id"
  | "run_id"
  | "step_id"
  | "version";
const ids = Array.from(
  { length: 8 },
  (_, index) =>
    `00000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
);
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
  version: "1",
  execution_state: "Running",
  business_state: {
    authority: "NOT_APPLICABLE",
    object_id: null,
    state: null,
    version: null,
    evidence_refs: [],
    not_applicable_reason: "SIMULATED步骤事件检查",
  },
  metering_state: "Unknown",
  audit_state: "Pending",
  snapshot_sequence: "0",
  cursor: "SIMULATED-step-initial",
  created_at: "2026-11-11T00:00:00Z",
  deadline_at: "2026-11-12T00:00:00Z",
};

function step(version: string, status: StepStatus): StepResult {
  const terminal = ["Succeeded", "Failed", "Skipped", "Cancelled"].includes(
    status,
  );
  return {
    schema_version: "1.0.0",
    environment_id: context.environment_id,
    organization_id: context.organization_id,
    run_id: run.run_id,
    step_id: ids[5]!,
    node_key: "SIMULATED-node",
    activation_no: 0,
    status,
    version,
    result_ref: status === "Succeeded" ? "SIMULATED-output" : null,
    blockers:
      status === "Waiting"
        ? [
            {
              schema_version: "1.0.0",
              environment_id: context.environment_id,
              organization_id: context.organization_id,
              run_id: run.run_id,
              step_id: ids[5]!,
              wait_id: ids[6]!,
              version: "1",
              kind: "EXTERNAL_RESULT",
              status: "Pending",
              object_id: ids[5]!,
              object_version: "1",
              parameter_hash: "0".repeat(64),
              responsible_principal_id: context.principal_id,
              responsible_role: null,
              expires_at: run.deadline_at,
              wake_condition_ref: "SIMULATED-original-result",
              question: null,
              answer_schema: null,
              source_ref: "SIMULATED-original-request",
              decision_ref: null,
              resolution_ref: null,
              evidence_refs: [],
            },
          ]
        : [],
    started_at: ["Ready", "Skipped"].includes(status) ? null : run.created_at,
    finished_at: terminal ? run.created_at : null,
    error:
      status === "Failed"
        ? {
            code: "SIMULATED_STEP_FAILURE",
            request_id: context.principal_id,
            message: "SIMULATED步骤失败",
            recovery_action: "CONTACT_OWNER",
            retryable: false,
            related_refs: [],
          }
        : null,
  };
}

async function withStepService(
  t: TestContext,
  status: StepStatus,
  firstType: StreamEvent["event_type"],
  fault: StepField | null,
  verify: (
    stream: RunStream,
    errors: unknown[],
    reads: string[],
    snapshots: () => number,
  ) => Promise<void>,
) {
  let snapshotCount = 0;
  let subscriptions = 0;
  const reads: string[] = [];
  const event = (
    sequence: string,
    version: string,
    event_type: StreamEvent["event_type"],
  ): StreamEvent => ({
    schema_version: "1.0.0",
    event_id: `10000000-0000-4000-8000-${sequence.padStart(12, "0")}`,
    event_type,
    run_id: run.run_id,
    environment_id: run.environment_id,
    organization_id: run.organization_id,
    sequence,
    cursor: `SIMULATED-step-${sequence}`,
    aggregate_version: String(Number(sequence) + 1),
    occurred_at: run.created_at,
    data: {
      kind: "resource_changed",
      object_id: ids[5]!,
      resource_type: "step",
      version,
      result_ref: `SIMULATED-step-result-${version}`,
    },
  });
  const server = createServer((request, response) => {
    response.setHeader("X-Senly-Environment", "SIMULATED");
    if (request.url === `/api/v1/runs/${run.run_id}/snapshot`) {
      snapshotCount++;
      const version = snapshotCount === 1 ? "1" : "4";
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(
        JSON.stringify({
          run:
            snapshotCount === 1
              ? run
              : {
                  ...run,
                  version: "4",
                  snapshot_sequence: "3",
                  cursor: "SIMULATED-step-3",
                },
          resources: [
            {
              object_id: ids[5],
              resource_type: "step",
              version,
              result_ref: `SIMULATED-step-result-${version}`,
            },
          ],
        }),
      );
      return;
    }
    if (request.url?.startsWith(`/api/v1/runs/${run.run_id}/events?`)) {
      subscriptions++;
      response.writeHead(200, {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-store",
      });
      if (subscriptions === 1) {
        const first = event("1", "2", firstType);
        response.write(
          `event: ${firstType}\ndata: ${JSON.stringify(first)}\n\n`,
        );
        response.write(
          `event: ${firstType}\ndata: ${JSON.stringify(first)}\n\n`,
        );
        response.write(
          `event: step.updated\ndata: ${JSON.stringify(event("3", "4", "step.updated"))}\n\n`,
        );
      } else
        response.write(
          `event: step.updated\ndata: ${JSON.stringify(event("4", "5", "step.updated"))}\n\n`,
        );
      return;
    }
    const url = new URL(request.url!, "http://127.0.0.1");
    const result = /^\/api\/v1\/results\/SIMULATED-step-result-([1245])$/.exec(
      url.pathname,
    );
    if (result) {
      const version = result[1]!;
      reads.push(version);
      const content = step(
        version,
        version === "1"
          ? status === "Skipped" || firstType === "step.started"
            ? "Ready"
            : "Running"
          : status,
      );
      if (fault && version === "2")
        content[fault] = fault === "version" ? "9" : ids[7]!;
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(
        JSON.stringify({
          result_ref: `SIMULATED-step-result-${version}`,
          schema_id: "urn:senly:lld:runtime:1.0.0#/$defs/StepResult",
          schema_version: "1.0.0",
          content,
        }),
      );
      return;
    }
    response.writeHead(404);
    response.end();
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const base = `http://127.0.0.1:${address.port}`;
  const nativeFetch = globalThis.fetch;
  const NativeSource = globalThis.EventSource;
  const dom = new JSDOM("", { pretendToBeVisual: true });
  globalThis.fetch = (input, init) =>
    nativeFetch(new URL(String(input), base), init);
  globalThis.EventSource = class extends NativeSource {
    constructor(url: string | URL) {
      super(new URL(url, base));
    }
  };
  globalThis.requestAnimationFrame = dom.window.requestAnimationFrame.bind(
    dom.window,
  );
  globalThis.cancelAnimationFrame = dom.window.cancelAnimationFrame.bind(
    dom.window,
  );
  const api = new ApiClient(() => "");
  const errors: unknown[] = [];
  const stream = new RunStream(
    api,
    context,
    run.run_id,
    createResourceReader(api, context, run.run_id, {}),
    () => {},
    (error) => errors.push(error),
  );
  let cleaned = false;
  const cleanup = async () => {
    if (cleaned) return;
    cleaned = true;
    stream.dispose();
    globalThis.fetch = nativeFetch;
    globalThis.EventSource = NativeSource;
    dom.window.close();
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  };
  t.after(cleanup);
  await stream.start();
  await verify(stream, errors, reads, () => snapshotCount);
  await cleanup();
}

test("AC-C05 Given SIMULATED步骤终态 When step.updated重复、缺口及恢复 Then 应用对应不可变结果后推进cursor", async (t) => {
  for (const status of ["Succeeded", "Failed", "Skipped", "Cancelled"] as const)
    await withStepService(
      t,
      status,
      "step.updated",
      null,
      async (stream, errors, reads, snapshots) => {
        await t.waitFor(() => assert.equal(stream.projection?.sequence, "4"), {
          timeout: 10000,
          interval: 10,
        });
        assert.deepEqual(errors, []);
        assert.equal(snapshots(), 2);
        assert.deepEqual(reads, ["1", "2", "4", "5"]);
        assert.equal(stream.projection?.cursor, "SIMULATED-step-4");
        assert.deepEqual(
          stream.projection?.resources.get(`step:${ids[5]}`)?.content,
          step("5", status),
        );
      },
    );
});

test("AC-C05 Given SIMULATED步骤结果 When 范围、步骤编号或版本不符 Then 拒绝应用并保留原cursor", async (t) => {
  for (const field of [
    "environment_id",
    "organization_id",
    "run_id",
    "step_id",
    "version",
  ] as const)
    await withStepService(
      t,
      "Succeeded",
      "step.updated",
      field,
      async (stream, errors, reads) => {
        await t.waitFor(() => assert.equal(stream.state, "error"), {
          timeout: 10000,
          interval: 10,
        });
        assert.equal(errors.length, 1);
        assert.deepEqual(reads, ["1", "2"]);
        assert.equal(stream.projection?.cursor, "SIMULATED-step-initial");
        assert.equal(stream.projection?.sequence, "0");
      },
    );
});

test("AC-C05 Given SIMULATED开始和等待事件 When 状态不匹配 Then 拒绝终态替代，合法状态正常恢复", async (t) => {
  for (const [event_type, status, valid] of [
    ["step.started", "Running", true],
    ["step.waiting", "Waiting", true],
    ["step.started", "Succeeded", false],
    ["step.waiting", "Failed", false],
  ] as const)
    await withStepService(
      t,
      status,
      event_type,
      null,
      async (stream, errors) => {
        if (valid) {
          await t.waitFor(
            () => assert.equal(stream.projection?.sequence, "4"),
            { timeout: 10000, interval: 10 },
          );
          assert.deepEqual(errors, []);
          assert.deepEqual(
            stream.projection?.resources.get(`step:${ids[5]}`)?.content,
            step("5", status),
          );
        } else {
          await t.waitFor(() => assert.equal(stream.state, "error"), {
            timeout: 10000,
            interval: 10,
          });
          assert.equal(errors.length, 1);
          assert.equal(stream.projection?.sequence, "0");
        }
      },
    );
});

import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import type { ServerResponse } from "node:http";
import { JSDOM } from "jsdom";
import type { RunView, StreamEvent } from "@senly/contracts";
import type { StepResult } from "@senly/contracts/runtime";
import { ApiClient } from "../../apps/web/src/lib/api.ts";
import { RunStream } from "../../apps/web/src/lib/run-stream.ts";
import { createResourceReader } from "../../apps/web/src/lib/resource-reader.ts";

test("AC-C05 Given SIMULATED资源读取与有界事件排队 When 队列超过256并重建 Then 旧读取终止不能覆盖新投影", async (t) => {
  const ids = Array.from(
    { length: 6 },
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
      not_applicable_reason: "SIMULATED事件队列检查",
    },
    metering_state: "Unknown",
    audit_state: "Pending",
    snapshot_sequence: "0",
    cursor: "SIMULATED-queue-initial",
    created_at: "2026-11-11T00:00:00Z",
    deadline_at: "2026-11-12T00:00:00Z",
  };
  const event = (sequence: number): StreamEvent => ({
    schema_version: "1.0.0",
    event_id: `30000000-0000-4000-8000-${String(sequence).padStart(12, "0")}`,
    event_type: "step.updated",
    run_id: run.run_id,
    environment_id: run.environment_id,
    organization_id: run.organization_id,
    sequence: String(sequence),
    cursor: `SIMULATED-queue-${sequence}`,
    aggregate_version: String(sequence + 1),
    occurred_at: run.created_at,
    data: {
      kind: "resource_changed",
      object_id: ids[5]!,
      resource_type: "step",
      version: String(sequence + 1),
      result_ref: `SIMULATED-queue-result-${sequence + 1}`,
    },
  });
  const reads: string[] = [];
  let snapshots = 0;
  let subscriptions = 0;
  let firstSource: ServerResponse | null = null;
  const server = createServer((request, response) => {
    response.setHeader("X-Senly-Environment", "SIMULATED");
    if (request.url === `/api/v1/runs/${run.run_id}/snapshot`) {
      snapshots++;
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(
        JSON.stringify({
          run:
            snapshots === 1
              ? run
              : {
                  ...run,
                  version: "260",
                  snapshot_sequence: "259",
                  cursor: "SIMULATED-queue-259",
                },
          resources:
            snapshots === 1
              ? []
              : [
                  {
                    resource_type: "step",
                    object_id: ids[5],
                    version: "260",
                    result_ref: "SIMULATED-queue-result-260",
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
      if (subscriptions === 1) firstSource = response;
      response.write(
        `event: step.updated\ndata: ${JSON.stringify(event(subscriptions === 1 ? 1 : 260))}\n\n`,
      );
      return;
    }
    const result = /^\/api\/v1\/results\/SIMULATED-queue-result-(\d+)$/.exec(
      new URL(request.url!, "http://127.0.0.1").pathname,
    );
    if (result) {
      const version = result[1]!;
      reads.push(version);
      if (version === "2") {
        assert.ok(firstSource);
        for (let sequence = 2; sequence <= 259; sequence++)
          firstSource.write(
            `event: step.updated\ndata: ${JSON.stringify(event(sequence))}\n\n`,
          );
        return;
      }
      const content: StepResult = {
        schema_version: "1.0.0",
        environment_id: context.environment_id,
        organization_id: context.organization_id,
        run_id: run.run_id,
        step_id: ids[5]!,
        node_key: "SIMULATED-node",
        activation_no: 0,
        status: "Succeeded",
        version,
        result_ref: "SIMULATED-original-output",
        blockers: [],
        started_at: run.created_at,
        finished_at: run.created_at,
        error: null,
      };
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(
        JSON.stringify({
          result_ref: `SIMULATED-queue-result-${version}`,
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
  t.after(async () => {
    stream.dispose();
    globalThis.fetch = nativeFetch;
    globalThis.EventSource = NativeSource;
    dom.window.close();
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  });
  await stream.start();
  await t.waitFor(() => assert.equal(stream.projection?.sequence, "260"), {
    timeout: 10000,
    interval: 10,
  });
  assert.deepEqual(errors, []);
  assert.equal(stream.state, "streaming");
  assert.equal(snapshots, 2);
  assert.equal(subscriptions, 2);
  assert.deepEqual(reads, ["2", "260", "261"]);
  assert.equal(
    stream.projection?.resources.get(`step:${ids[5]}`)?.pointer.version,
    "261",
  );
  assert.equal(stream.projection?.cursor, "SIMULATED-queue-260");
});

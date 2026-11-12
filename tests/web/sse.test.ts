import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { JSDOM } from "jsdom";
import { ApiClient } from "../../apps/web/src/lib/api.ts";
import { RunStream } from "../../apps/web/src/lib/run-stream.ts";
import { createResourceReader } from "../../apps/web/src/lib/resource-reader.ts";
import type { RunView, StreamEvent } from "@senly/contracts";

test("AC-C05 Given SIMULATED HTTP与标准SSE When UTF-8跨字节、重复和序号缺口 Then 同水位重建并保留四类状态", async (t) => {
  const ids = Array.from(
    { length: 7 },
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
  let snapshots = 0;
  let subscriptions = 0;
  let finished = false;
  let cancelled = false;
  let revoked = false;
  let cancellations = 0;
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
      not_applicable_reason: "SIMULATED流验证",
    },
    metering_state: "Unknown",
    audit_state: "Pending",
    snapshot_sequence: "0",
    cursor: "initial-opaque",
    created_at: "2026-11-11T00:00:00Z",
    deadline_at: "2026-11-12T00:00:00Z",
  };
  const pointer = {
    object_id: ids[5]!,
    resource_type: "message",
    version: "1",
    result_ref: "message-result",
  };
  const event = (
    sequence: string,
    data: StreamEvent["data"],
    event_type: StreamEvent["event_type"],
  ): StreamEvent => ({
    schema_version: "1.0.0",
    event_id: sequence === "1" ? ids[6]! : ids[4]!,
    event_type,
    run_id: run.run_id,
    environment_id: run.environment_id,
    organization_id: run.organization_id,
    sequence,
    cursor: `opaque-${sequence}`,
    aggregate_version: "1",
    occurred_at: run.created_at,
    data,
  });
  const server = createServer((request, response) => {
    response.setHeader("X-Senly-Environment", "SIMULATED");
    if (request.url === `/api/v1/runs/${run.run_id}`) {
      response.setHeader("Content-Type", "application/json");
      response.end(
        JSON.stringify(
          finished
            ? {
                ...run,
                execution_state: "Succeeded",
                snapshot_sequence: "4",
                cursor: "opaque-4",
              }
            : run,
        ),
      );
      return;
    }
    if (request.url === "/api/v1/session") {
      response.setHeader("Content-Type", "application/json");
      if (revoked) {
        response.writeHead(403);
        response.end(
          JSON.stringify({
            code: "ACCESS_REVOKED",
            request_id: ids[0],
            message: "SIMULATED授权已经撤销",
            recovery_action: "REQUEST_ACCESS",
            retryable: false,
            related_refs: [],
          }),
        );
      } else
        response.end(
          JSON.stringify({
            principal: {
              principal_id: ids[0],
              kind: "EMPLOYEE",
              display_name: "SIMULATED员工",
              status: "ACTIVE",
            },
            memberships: [
              {
                organization_id: ids[2],
                valid_from: run.created_at,
                valid_until: null,
              },
            ],
            policy_version: "1",
            capabilities: [],
          }),
        );
      return;
    }
    if (request.url?.includes("/events/cursor?")) {
      response.writeHead(410, { "Content-Type": "application/json" });
      response.end(
        JSON.stringify({
          code: "CURSOR_EXPIRED",
          request_id: ids[0],
          message: "SIMULATED游标过期",
          recovery_action: "RESUME_STREAM",
          retryable: false,
          related_refs: [],
        }),
      );
      return;
    }
    if (request.url === `/api/v1/runs/${run.run_id}/cancel`) {
      cancellations++;
      assert.equal(
        request.headers["idempotency-key"],
        "SIMULATED-cancel-action",
      );
      cancelled = !finished;
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(
        JSON.stringify({
          run: {
            ...run,
            execution_state: finished ? "Succeeded" : "Cancelled",
            snapshot_sequence: "4",
            cursor: "opaque-4",
          },
          changed: !finished,
        }),
      );
      return;
    }
    if (request.url?.startsWith(`/api/v1/runs/${run.run_id}/events?`)) {
      subscriptions++;
      response.writeHead(200, {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
      });
      if (subscriptions === 1) {
        const delta = event(
          "1",
          {
            kind: "delta",
            message_id: ids[5]!,
            part_index: 0,
            delta: "你好🙂",
          },
          "message.delta",
        );
        const bytes = Buffer.from(
          `event: message.delta\ndata: ${JSON.stringify(delta)}\n\n`,
        );
        const split = bytes.indexOf(Buffer.from("你好")) + 1;
        response.write(bytes.subarray(0, split));
        response.write(bytes.subarray(split));
        response.write(`data: ${JSON.stringify(delta)}\n\n`);
        const gap = event(
          "3",
          {
            kind: "snapshot",
            run: { ...run, snapshot_sequence: "3", cursor: "opaque-3" },
          },
          "run.state_changed",
        );
        response.write(`data: ${JSON.stringify(gap)}\n\n`);
      } else {
        finished = true;
        const finalEvent = event(
          "4",
          {
            kind: "snapshot",
            run: {
              ...run,
              execution_state: "Succeeded",
              snapshot_sequence: "4",
              cursor: "opaque-4",
            },
          },
          "run.finished",
        );
        response.write(
          `event: run.finished\ndata: ${JSON.stringify(finalEvent)}\n\n`,
        );
      }
      return;
    }
    response.setHeader("Content-Type", "application/json");
    if (request.url === `/api/v1/runs/${run.run_id}/snapshot`) {
      snapshots++;
      response.end(
        JSON.stringify({
          run: cancelled
            ? {
                ...run,
                execution_state: "Cancelled",
                snapshot_sequence: "4",
                cursor: "opaque-4",
              }
            : finished
              ? {
                  ...run,
                  execution_state: "Succeeded",
                  snapshot_sequence: "4",
                  cursor: "opaque-4",
                }
              : snapshots === 1
                ? run
                : { ...run, snapshot_sequence: "3", cursor: "opaque-3" },
          resources: [pointer],
        }),
      );
      return;
    }
    if (request.url === "/api/v1/results/message-result") {
      response.end(
        JSON.stringify({
          result_ref: "message-result",
          schema_id: "urn:senly:lld:shared:1.0.0#/$defs/MessageResult",
          schema_version: "1.0.0",
          content: {
            schema_version: "1.0.0",
            message_id: ids[5],
            status: "Streaming",
            content_ref: "body-result",
            reference_ids: [],
            verified: false,
            summary: null,
            next_part_index: snapshots === 1 ? 0 : 1,
          },
        }),
      );
      return;
    }
    if (request.url === "/api/v1/results/body-result") {
      response.end(
        JSON.stringify({
          result_ref: "body-result",
          schema_id: "urn:senly:lld:shared:1.0.0#/$defs/MessageContent",
          schema_version: "1.0.0",
          content: {
            schema_version: "1.0.0",
            environment_id: context.environment_id,
            organization_id: context.organization_id,
            run_id: run.run_id,
            message_id: ids[5],
            message_version: "1",
            text: snapshots === 1 ? "" : "你好🙂",
            next_part_index: snapshots === 1 ? 0 : 1,
          },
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
  const originalFetch = globalThis.fetch;
  const NativeSource = globalThis.EventSource;
  const dom = new JSDOM("", { pretendToBeVisual: true });
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), base), init);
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
  const api = new ApiClient(() => "SIMULATED-CSRF");
  const failures: unknown[] = [];
  const stream = new RunStream(
    api,
    context,
    run.run_id,
    createResourceReader(api, context, run.run_id, {}),
    () => {},
    (error) => failures.push(error),
  );
  t.after(() => {
    stream.dispose();
    globalThis.fetch = originalFetch;
    globalThis.EventSource = NativeSource;
    dom.window.close();
    server.closeAllConnections();
    server.close();
  });
  await stream.start();
  await t.waitFor(() => assert.equal(stream.state, "completed"), {
    timeout: 10000,
    interval: 20,
  });
  assert.deepEqual(failures, []);
  assert.equal(snapshots, 2);
  assert.equal(subscriptions, 2);
  assert.equal(
    stream.projection?.resources.get(`message:${ids[5]}`)?.message?.text,
    "你好🙂",
  );
  assert.equal(stream.projection?.cursor, "opaque-4");
  assert.equal(stream.projection?.run.execution_state, "Succeeded");
  assert.equal(stream.projection?.run.metering_state, "Unknown");
  assert.equal(stream.projection?.run.audit_state, "Pending");
  await stream
    .recover()
    .then(undefined, (error) => stream.rebuildExpired(error));
  assert.equal(snapshots, 3);
  assert.equal(subscriptions, 2);
  assert.equal(stream.projection?.cursor, "opaque-4");
  await stream.cancel("SIMULATED取消", "SIMULATED-cancel-action");
  assert.equal(cancellations, 1);
  assert.equal(stream.projection?.run.execution_state, "Succeeded");
  assert.equal(subscriptions, 2);
  revoked = true;
  await stream.recover().then(undefined, (error) => stream.fail(error));
  assert.equal(stream.projection, null);
  assert.equal(stream.state, "error");
});

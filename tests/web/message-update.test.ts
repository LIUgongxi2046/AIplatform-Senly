import assert from "node:assert/strict";
import test from "node:test";
import type { TestContext } from "node:test";
import { createServer } from "node:http";
import { JSDOM } from "jsdom";
import type { MessageResult, RunView, StreamEvent } from "@senly/contracts";
import { ApiClient } from "../../apps/web/src/lib/api.ts";
import { RunStream } from "../../apps/web/src/lib/run-stream.ts";
import { createResourceReader } from "../../apps/web/src/lib/resource-reader.ts";

type MessageStatus = MessageResult["status"];
type Fault =
  | "metadata_id"
  | "environment_id"
  | "organization_id"
  | "run_id"
  | "message_id"
  | "message_version"
  | "next_part_index"
  | "body_ref"
  | "body_schema"
  | "body_schema_version"
  | "denied";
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
const text = "SIMULATED中断前已取得的正文🙂";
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
    not_applicable_reason: "SIMULATED消息更新检查",
  },
  metering_state: "Unknown",
  audit_state: "Pending",
  snapshot_sequence: "0",
  cursor: "SIMULATED-message-initial",
  created_at: "2026-11-11T00:00:00Z",
  deadline_at: "2026-11-12T00:00:00Z",
};

async function withMessageService(
  t: TestContext,
  status: MessageStatus,
  fault: Fault | null,
  firstType: StreamEvent["event_type"],
  lateDelta: boolean,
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
    event_id: `20000000-0000-4000-8000-${sequence.padStart(12, "0")}`,
    event_type,
    run_id: run.run_id,
    environment_id: run.environment_id,
    organization_id: run.organization_id,
    sequence,
    cursor: `SIMULATED-message-${sequence}`,
    aggregate_version: String(Number(sequence) + 1),
    occurred_at: run.created_at,
    data:
      event_type === "message.delta"
        ? {
            kind: "delta",
            message_id: ids[5]!,
            part_index: 1,
            delta: "SIMULATED不应追加的内容",
          }
        : {
            kind: "resource_changed",
            object_id: ids[5]!,
            resource_type: "message",
            version,
            result_ref: `SIMULATED-message-result-${version}`,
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
                  cursor: "SIMULATED-message-3",
                },
          resources: [
            {
              object_id: ids[5],
              resource_type: "message",
              version,
              result_ref: `SIMULATED-message-result-${version}`,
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
        if (lateDelta)
          response.write(
            `event: message.delta\ndata: ${JSON.stringify(event("2", "3", "message.delta"))}\n\n`,
          );
        else
          response.write(
            `event: message.updated\ndata: ${JSON.stringify(event("3", "4", "message.updated"))}\n\n`,
          );
      } else
        response.write(
          `event: message.updated\ndata: ${JSON.stringify(event("4", "5", "message.updated"))}\n\n`,
        );
      return;
    }
    const result =
      /^\/api\/v1\/results\/SIMULATED-(message|body)-result-([1245])$/.exec(
        new URL(request.url!, "http://127.0.0.1").pathname,
      );
    if (result) {
      const kind = result[1]!;
      const version = result[2]!;
      reads.push(`${kind}-${version}`);
      response.setHeader("Content-Type", "application/json");
      if (kind === "body" && version === "2" && fault === "denied") {
        response.writeHead(403);
        response.end(
          JSON.stringify({
            code: "ACCESS_REVOKED",
            request_id: context.principal_id,
            message: "SIMULATED正文访问已经撤销",
            recovery_action: "REQUEST_ACCESS",
            retryable: false,
            related_refs: [],
          }),
        );
        return;
      }
      const currentStatus = version === "1" ? "Streaming" : status;
      const metadata = {
        schema_version: "1.0.0",
        message_id:
          version === "2" && fault === "metadata_id" ? ids[7] : ids[5],
        status: currentStatus,
        content_ref: `SIMULATED-body-result-${version}`,
        reference_ids: [],
        verified: currentStatus === "Completed",
        summary: currentStatus === "Completed" ? "SIMULATED最终摘要" : null,
        next_part_index: 1,
      };
      const body = {
        schema_version: "1.0.0",
        environment_id: context.environment_id,
        organization_id: context.organization_id,
        run_id: run.run_id,
        message_id: ids[5]!,
        message_version: version,
        text,
        next_part_index: 1,
      };
      if (kind === "body" && version === "2") {
        if (
          fault === "environment_id" ||
          fault === "organization_id" ||
          fault === "run_id" ||
          fault === "message_id"
        )
          body[fault] = ids[7]!;
        if (fault === "message_version") body.message_version = "9";
        if (fault === "next_part_index") body.next_part_index = 2;
      }
      const schema = kind === "message" ? "MessageResult" : "MessageContent";
      response.end(
        JSON.stringify({
          result_ref:
            kind === "body" && version === "2" && fault === "body_ref"
              ? "SIMULATED-wrong-reference"
              : `SIMULATED-${kind}-result-${version}`,
          schema_id:
            kind === "body" && version === "2" && fault === "body_schema"
              ? "urn:senly:lld:shared:1.0.0#/$defs/MessageResult"
              : `urn:senly:lld:shared:1.0.0#/$defs/${schema}`,
          schema_version:
            kind === "body" &&
            version === "2" &&
            fault === "body_schema_version"
              ? "2.0.0"
              : "1.0.0",
          content: kind === "message" ? metadata : body,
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

test("AC-C05 Given SIMULATED消息更新 When Interrupted资源重复、缺口及恢复 Then 保留累计正文和未完成状态", async (t) => {
  for (const status of ["Streaming", "Completed", "Interrupted"] as const)
    await withMessageService(
      t,
      status,
      null,
      "message.updated",
      false,
      async (stream, errors, reads, snapshots) => {
        await t.waitFor(() => assert.equal(stream.projection?.sequence, "4"), {
          timeout: 10000,
          interval: 10,
        });
        assert.deepEqual(errors, []);
        assert.equal(snapshots(), 2);
        assert.deepEqual(reads, [
          "message-1",
          "body-1",
          "message-2",
          "body-2",
          "message-4",
          "body-4",
          "message-5",
          "body-5",
        ]);
        const message = stream.projection?.resources.get(
          `message:${ids[5]}`,
        )?.message;
        assert.equal(message?.text, text);
        assert.equal(message?.result.status, status);
        assert.equal(message?.result.verified, status === "Completed");
        assert.equal(message?.result.next_part_index, 1);
        assert.equal(stream.projection?.cursor, "SIMULATED-message-4");
      },
    );
});

test("AC-C05 Given SIMULATED消息更新 When 正文范围、引用、编号、版本或增量位置不符 Then 保留原cursor并拒绝结果", async (t) => {
  for (const fault of [
    "metadata_id",
    "environment_id",
    "organization_id",
    "run_id",
    "message_id",
    "message_version",
    "next_part_index",
    "body_ref",
    "body_schema",
    "body_schema_version",
  ] as const)
    await withMessageService(
      t,
      "Interrupted",
      fault,
      "message.updated",
      false,
      async (stream, errors) => {
        await t.waitFor(() => assert.equal(stream.state, "error"), {
          timeout: 10000,
          interval: 10,
        });
        assert.equal(errors.length, 1);
        assert.equal(stream.projection?.cursor, "SIMULATED-message-initial");
        assert.equal(
          stream.projection?.resources.get(`message:${ids[5]}`)?.message?.text,
          text,
        );
      },
    );
});

test("AC-C05 Given SIMULATED当前授权 When 正文读取撤权 Then 清除原正文与投影", async (t) => {
  await withMessageService(
    t,
    "Interrupted",
    "denied",
    "message.updated",
    false,
    async (stream, errors) => {
      await t.waitFor(() => assert.equal(stream.state, "error"), {
        timeout: 10000,
        interval: 10,
      });
      assert.equal(errors.length, 1);
      assert.equal(stream.projection, null);
    },
  );
});

test("AC-C05 Given SIMULATED中断或完成消息 When 继续delta或以非完成状态发布message.completed Then 拒绝推进", async (t) => {
  for (const status of ["Interrupted", "Completed"] as const)
    await withMessageService(
      t,
      status,
      null,
      "message.updated",
      true,
      async (stream, errors) => {
        await t.waitFor(() => assert.equal(stream.state, "error"), {
          timeout: 10000,
          interval: 10,
        });
        assert.equal(errors.length, 1);
        assert.equal(stream.projection?.sequence, "1");
        assert.equal(
          stream.projection?.resources.get(`message:${ids[5]}`)?.message?.text,
          text,
        );
      },
    );
  for (const status of ["Streaming", "Interrupted"] as const)
    await withMessageService(
      t,
      status,
      null,
      "message.completed",
      false,
      async (stream, errors) => {
        await t.waitFor(() => assert.equal(stream.state, "error"), {
          timeout: 10000,
          interval: 10,
        });
        assert.equal(errors.length, 1);
        assert.equal(stream.projection?.sequence, "0");
      },
    );
});

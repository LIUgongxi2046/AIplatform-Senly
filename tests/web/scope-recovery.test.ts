import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import type { ServerResponse } from "node:http";
import { QueryClient } from "@tanstack/react-query";
import type { SessionScope, SessionView } from "@senly/contracts/core";
import type { RunView } from "@senly/contracts";
import type { StepResult } from "@senly/contracts/runtime";
import { ApiClient } from "../../apps/web/src/lib/api.ts";
import {
  createContextStore,
  resourceKey,
  scopeIdentity,
} from "../../apps/web/src/app/context.ts";
import { createResourceReader } from "../../apps/web/src/lib/resource-reader.ts";
import {
  ContextChangedError,
  RunStream,
} from "../../apps/web/src/lib/run-stream.ts";

test("AX-FR14 Given SIMULATED同组织正常Session读取 When 会话范围、任职、岗位或用途变化 Then 拒绝旧流恢复并清理投影", async (t) => {
  const ids = Array.from(
    { length: 9 },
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
  const scope: SessionScope = {
    scope_id: ids[4]!,
    scope_version: "1",
    environment_id: context.environment_id,
    organization_id: context.organization_id,
    membership_id: ids[5]!,
    position_id: ids[6]!,
    purpose: "SIMULATED-review",
    policy_version: "1",
    selected_at: "2026-11-11T00:00:00Z",
    expires_at: "2026-11-12T00:00:00Z",
  };
  const run: RunView = {
    run_id: ids[3]!,
    environment_id: context.environment_id,
    organization_id: context.organization_id,
    initiator_id: context.principal_id,
    manifest_id: ids[7]!,
    version: "1",
    execution_state: "Running",
    business_state: {
      authority: "NOT_APPLICABLE",
      object_id: null,
      state: null,
      version: null,
      evidence_refs: [],
      not_applicable_reason: "SIMULATED会话范围检查",
    },
    metering_state: "Unknown",
    audit_state: "Pending",
    snapshot_sequence: "0",
    cursor: "SIMULATED-scope-cursor",
    created_at: scope.selected_at,
    deadline_at: scope.expires_at,
  };
  const session: SessionView = {
    principal: {
      principal_id: context.principal_id,
      kind: "EMPLOYEE",
      display_name: "SIMULATED员工",
      status: "Active",
    },
    memberships: [
      {
        organization_id: context.organization_id,
        membership_id: scope.membership_id,
        position_id: scope.position_id,
        role_ids: [],
        valid_from: scope.selected_at,
        valid_until: null,
      },
    ],
    capabilities: [
      {
        environment_id: context.environment_id,
        organization_id: context.organization_id,
        resource_id: run.run_id,
        action: "run.read",
        purpose: scope.purpose,
      },
    ],
    policy_version: "1",
  };
  let current: SessionView = session;
  let cursorReads = 0;
  let sessionReads = 0;
  let delayedResponse: ServerResponse | null = null;
  const server = createServer((request, response) => {
    response.setHeader("X-Senly-Environment", "SIMULATED");
    if (request.url === "/api/v1/session") {
      sessionReads++;
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(JSON.stringify(current));
      return;
    }
    if (request.url === "/api/v1/results/SIMULATED-delayed-step") {
      delayedResponse = response;
      return;
    }
    if (request.url === `/api/v1/runs/${run.run_id}/snapshot`) {
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(JSON.stringify({ run, resources: [] }));
      return;
    }
    if (request.url?.startsWith(`/api/v1/runs/${run.run_id}/events/cursor?`)) {
      cursorReads++;
      response.writeHead(204);
      response.end();
      return;
    }
    if (request.url?.startsWith(`/api/v1/runs/${run.run_id}/events?`)) {
      response.writeHead(200, { "Content-Type": "text/event-stream" });
      response.flushHeaders();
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
  globalThis.fetch = (input, init) =>
    nativeFetch(new URL(String(input), base), init);
  globalThis.EventSource = class extends NativeSource {
    constructor(url: string | URL) {
      super(new URL(url, base));
    }
  };
  t.after(async () => {
    globalThis.fetch = nativeFetch;
    globalThis.EventSource = NativeSource;
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  });
  const api = new ApiClient(() => "SIMULATED-CSRF");
  for (const change of [
    { scope_id: ids[8]! },
    { scope_version: "2" },
    { membership_id: ids[8]! },
    { position_id: ids[8]! },
    { purpose: "SIMULATED-export" },
  ]) {
    current = { ...session, current_scope: { ...scope, ...change } };
    const original = {
      ...context,
      scope_id: scope.scope_id,
      scope_version: scope.scope_version,
      membership_id: scope.membership_id,
      position_id: scope.position_id,
      purpose: scope.purpose,
    };
    const stream = new RunStream(
      api,
      original,
      run.run_id,
      async () => {
        throw new Error("当前空快照不需要读取资源");
      },
      () => {},
      (error) => {
        throw error;
      },
    );
    try {
      await stream.start();
      await assert.rejects(stream.recover(), ContextChangedError);
      assert.equal(stream.projection, null);
      assert.equal(stream.state, "idle");
      assert.equal(cursorReads, 0);
    } finally {
      stream.dispose();
    }
  }
  assert.equal(sessionReads, 5);
  current = session;
  const legacy = new RunStream(
    api,
    context,
    run.run_id,
    async () => {
      throw new Error("当前空快照不需要读取资源");
    },
    () => {},
    (error) => {
      throw error;
    },
  );
  try {
    await legacy.start();
    await legacy.recover();
    assert.equal(cursorReads, 1);
    assert.equal(legacy.projection?.cursor, run.cursor);
  } finally {
    legacy.dispose();
  }

  for (const change of [
    { scope_version: "2", membership_id: ids[8]!, position_id: ids[8]! },
    { scope_version: "2", purpose: "SIMULATED-export" },
  ]) {
    delayedResponse = null;
    const client = new QueryClient({
      defaultOptions: { queries: { gcTime: 0 } },
    });
    const store = createContextStore(client);
    const original = { ...context, ...scopeIdentity(scope) };
    store.replace({ ...session, current_scope: scope }, original);
    const before = store.store.getState().context!;
    const stream = new RunStream(
      api,
      before,
      run.run_id,
      createResourceReader(api, before, run.run_id, {}),
      () => {},
      (error) => {
        throw error;
      },
    );
    store.registerCleanup(() => stream.dispose());
    try {
      await stream.start();
      client.setQueryData(resourceKey(before, "run"), run);
      const receiving = stream.apply({
        schema_version: "1.0.0",
        event_id: ids[7]!,
        event_type: "step.updated",
        environment_id: context.environment_id,
        organization_id: context.organization_id,
        run_id: run.run_id,
        sequence: "1",
        cursor: "SIMULATED-delayed-cursor",
        aggregate_version: "2",
        occurred_at: scope.selected_at,
        data: {
          kind: "resource_changed",
          resource_type: "step",
          object_id: ids[8]!,
          version: "1",
          result_ref: "SIMULATED-delayed-step",
        },
      });
      await t.waitFor(() => assert.ok(delayedResponse), {
        timeout: 5000,
        interval: 10,
      });
      const selected = { ...scope, ...change };
      store.replace(
        { ...session, current_scope: selected },
        { ...context, ...scopeIdentity(selected) },
      );
      await assert.rejects(receiving, { name: "AbortError" });
      const content: StepResult = {
        schema_version: "1.0.0",
        environment_id: context.environment_id,
        organization_id: context.organization_id,
        run_id: run.run_id,
        step_id: ids[8]!,
        node_key: "SIMULATED-delayed-node",
        activation_no: 0,
        status: "Running",
        version: "1",
        result_ref: null,
        blockers: [],
        started_at: scope.selected_at,
        finished_at: null,
        error: null,
      };
      const response = delayedResponse as ServerResponse | null;
      assert.ok(response);
      response.end(
        JSON.stringify({
          result_ref: "SIMULATED-delayed-step",
          schema_id: "urn:senly:lld:runtime:1.0.0#/$defs/StepResult",
          schema_version: "1.0.0",
          content,
        }),
      );
      assert.equal(stream.projection, null);
      assert.equal(client.getQueryData(resourceKey(before, "run")), undefined);
      assert.equal(store.store.getState().context?.scope_version, "2");
      assert.ok(
        store.store.getState().context!.request_epoch > before.request_epoch,
      );
    } finally {
      stream.dispose();
      client.clear();
    }
  }
});

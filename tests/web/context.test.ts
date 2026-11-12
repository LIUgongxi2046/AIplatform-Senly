import assert from "node:assert/strict";
import test from "node:test";
import { QueryClient } from "@tanstack/react-query";
import {
  createContextStore,
  resourceKey,
  sameContext,
  permitted,
} from "../../apps/web/src/app/context.ts";

const context = {
  principal_id: "simulated-employee",
  environment_id: "ENV01-SIMULATED",
  organization_id: "simulated-org",
  policy_version: "1",
  screen_id: "R02",
  object_id: "run",
  object_version: "9007199254740993",
  session_id: null,
};
test("AC-C05 Given SIMULATED范围 When 切换身份 Then 清除业务缓存并拒绝旧epoch", () => {
  const client = new QueryClient();
  const store = createContextStore(client);
  store.replace(null, context);
  const first = store.store.getState().context!;
  let closed = 0;
  store.registerCleanup(() => {
    closed++;
  });
  client.setQueryData(resourceKey(first, "run"), "授权正文");
  client.setQueryData(["session"], "当前会话");
  store.replace(null, null);
  store.replace(null, {
    ...context,
    principal_id: "another-simulated-employee",
  });
  const current = store.store.getState().context!;
  assert.equal(client.getQueryData(resourceKey(first, "run")), undefined);
  assert.equal(client.getQueryData(["session"]), "当前会话");
  assert.equal(closed, 2);
  assert.ok(current.request_epoch > first.request_epoch);
  assert.equal(sameContext(first, current), false);
});

test("AC-C05 Given SIMULATED权限 When 当前用途不符 Then 界面拒绝操作", () => {
  const current = { ...context, request_epoch: 1 };
  const session = {
    principal: {
      principal_id: context.principal_id,
      kind: "EMPLOYEE" as const,
      display_name: "模拟员工",
      status: "ACTIVE",
    },
    memberships: [],
    policy_version: "1",
    capabilities: [
      {
        environment_id: context.environment_id,
        organization_id: context.organization_id,
        resource_id: "run",
        action: "read",
        purpose: "review",
      },
    ],
  };
  assert.equal(permitted(session, current, "run", "read", "review"), true);
  assert.equal(permitted(session, current, "run", "read", "export"), false);
});

test("AX-FR14 Given 同组织与策略版本 When 岗位、用途或会话范围版本变化 Then 使用独立缓存身份并清理旧请求", () => {
  const original = {
    ...context,
    scope_id: "SIMULATED-scope",
    scope_version: "1",
    membership_id: "SIMULATED-membership-1",
    position_id: "SIMULATED-position-1",
    purpose: "SIMULATED-review",
    request_epoch: 1,
  };
  for (const change of [
    { scope_id: "SIMULATED-next-scope" },
    { scope_version: "2" },
    { membership_id: "SIMULATED-membership-2" },
    { position_id: "SIMULATED-position-2" },
    { purpose: "SIMULATED-export" },
  ]) {
    const client = new QueryClient();
    const store = createContextStore(client);
    const pending = new AbortController();
    store.replace(null, original);
    store.registerCleanup(() => pending.abort());
    const before = store.store.getState().context!;
    client.setQueryData(resourceKey(before, "run"), "SIMULATED原范围内容");
    const selected = { ...before, ...change };
    assert.notDeepEqual(
      resourceKey(before, "run"),
      resourceKey(selected, "run"),
    );
    assert.equal(sameContext(before, selected), false);
    store.replace(null, selected);
    const current = store.store.getState().context!;
    assert.equal(pending.signal.aborted, true);
    assert.equal(client.getQueryData(resourceKey(before, "run")), undefined);
    assert.ok(current.request_epoch > before.request_epoch);
    assert.equal(sameContext(before, current), false);
  }
});

test("AX-FR14 Given 当前会话范围 When 相同员工组织策略持有旧岗位或用途 Then 界面权限提示拒绝旧范围", () => {
  const scope = {
    scope_id: "SIMULATED-scope",
    scope_version: "2",
    environment_id: context.environment_id,
    organization_id: context.organization_id,
    membership_id: "SIMULATED-membership",
    position_id: "SIMULATED-position",
    purpose: "review",
    policy_version: context.policy_version,
    selected_at: "2026-11-11T00:00:00Z",
    expires_at: "2026-11-12T00:00:00Z",
  };
  const session = {
    principal: {
      principal_id: context.principal_id,
      kind: "EMPLOYEE" as const,
      display_name: "SIMULATED员工",
      status: "ACTIVE",
    },
    memberships: [],
    capabilities: [
      {
        environment_id: context.environment_id,
        organization_id: context.organization_id,
        resource_id: "run",
        action: "read",
        purpose: "review",
      },
    ],
    policy_version: context.policy_version,
    current_scope: scope,
  };
  const current = {
    ...context,
    scope_id: scope.scope_id,
    scope_version: scope.scope_version,
    membership_id: scope.membership_id,
    position_id: scope.position_id,
    purpose: scope.purpose,
    request_epoch: 1,
  };
  assert.equal(permitted(session, current, "run", "read", "review"), true);
  for (const change of [
    { scope_version: "1" },
    { membership_id: "SIMULATED-other-membership" },
    { position_id: "SIMULATED-other-position" },
    { purpose: "other" },
  ])
    assert.equal(
      permitted(session, { ...current, ...change }, "run", "read", "review"),
      false,
    );
  const {
    scope_id,
    scope_version,
    membership_id,
    position_id,
    purpose,
    ...legacy
  } = current;
  assert.ok(
    scope_id && scope_version && membership_id && position_id && purpose,
  );
  const { current_scope, ...legacySession } = session;
  assert.ok(current_scope);
  assert.equal(permitted(legacySession, legacy, "run", "read", "review"), true);
});

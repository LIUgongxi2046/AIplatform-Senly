import assert from "node:assert/strict";
import test from "node:test";
import { sameSessionScope } from "../../apps/web/src/app/context.ts";
import type { ViewContext } from "../../apps/web/src/app/context.ts";
import type { SessionView } from "@senly/contracts/core";

test("AX-FR14 Given 原Run具有独立组织范围 When 当前选择其他组织 Then 保留当前选择身份并独立核验任务范围", () => {
  const scope = {
    scope_id: "SIMULATED-scope",
    scope_version: "4",
    environment_id: "SIMULATED-environment",
    organization_id: "SIMULATED-current-organization",
    membership_id: "SIMULATED-membership",
    position_id: "SIMULATED-position",
    purpose: "review",
    policy_version: "1",
    selected_at: "2026-11-11T00:00:00Z",
    expires_at: "2026-11-12T00:00:00Z",
  };
  const session: SessionView = {
    principal: {
      principal_id: "SIMULATED-principal",
      kind: "EMPLOYEE",
      display_name: "SIMULATED员工",
      status: "ACTIVE",
    },
    memberships: [],
    capabilities: [],
    policy_version: "1",
    current_scope: scope,
  };
  const context: ViewContext = {
    ...scope,
    organization_id: "SIMULATED-original-organization",
    principal_id: session.principal.principal_id,
    screen_id: "R02",
    object_id: "SIMULATED-run",
    object_version: null,
    session_id: null,
    request_epoch: 1,
    scope_source: "RUN",
  };
  assert.equal(sameSessionScope(context, session), true);
  assert.equal(
    sameSessionScope({ ...context, scope_source: "SESSION" }, session),
    false,
  );
  for (const change of [
    { scope_id: "SIMULATED-next-scope" },
    { scope_version: "5" },
    { membership_id: "SIMULATED-next-membership" },
    { position_id: "SIMULATED-next-position" },
    { purpose: "export" },
    { policy_version: "2" },
  ])
    assert.equal(sameSessionScope({ ...context, ...change }, session), false);
});

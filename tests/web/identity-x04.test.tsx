import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { AccountPage } from "../../apps/web/src/features/identity/SessionPages";
import { baseContext, ids, renderIdentityScreen } from "./identity-render-harness";

const session = {
  principal: {
    principal_id: ids.principal,
    kind: "EMPLOYEE",
    display_name: "SIMULATED李晓晴",
    status: "Active",
  },
  memberships: [
    {
      organization_id: ids.organization,
      organization_name: "大药业集团",
      membership_id: ids.membership,
      position_id: ids.position,
      role_ids: [],
      valid_from: "2026-01-01T00:00:00Z",
      valid_until: null,
    },
  ],
  capabilities: [],
  policy_version: "1",
  current_scope: {
    scope_id: ids.scope,
    scope_version: "1",
    environment_id: ids.environment,
    organization_id: ids.organization,
    membership_id: ids.membership,
    position_id: ids.position,
    purpose: "SIMULATED身份管理",
    policy_version: "1",
    selected_at: "2026-11-17T00:00:00Z",
    expires_at: "2026-11-18T00:00:00Z",
  },
};

test("X04 账户与会话读取当前身份并显示有效任职与退出入口", async (t) => {
  const { screen, waitFor, requests } = await renderIdentityScreen(
    t,
    <AccountPage {...baseContext("X04")} />,
    () => ({ body: session }),
  );
  await waitFor(() => assert.ok(screen.getByDisplayValue("SIMULATED李晓晴")));
  assert.equal(requests[0]?.path, "/api/v1/session");
  assert.ok(screen.getAllByText("大药业集团").length > 0);
  assert.equal(screen.queryByText(ids.organization), null);
  assert.ok(screen.getByRole("button", { name: "退出当前会话" }));
});

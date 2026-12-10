import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { SessionScopePage } from "../../apps/web/src/features/identity/SessionScopePage";
import { ApiClient } from "../../apps/web/src/lib/api";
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
  current_scope: null,
};

test("L02 组织与岗位选择显示可信身份并要求明确选择", async (t) => {
  const api = new ApiClient(() => "SIMULATED-csrf");
  const { screen } = await renderIdentityScreen(
    t,
    <SessionScopePage
      api={api}
      session={session}
      refresh={async () => session}
      selected={() => undefined}
    />,
    () => ({ status: 404, body: {} }),
  );
  assert.ok(screen.getByRole("form", { name: "组织与岗位选择" }));
  assert.equal(screen.getAllByDisplayValue("SIMULATED李晓晴").length, 1);
  const organization = screen.getByRole("option", { name: "大药业集团" });
  assert.equal(organization.getAttribute("value"), ids.organization);
  assert.ok(screen.getByRole("button", { name: "进入工作空间" }));
});

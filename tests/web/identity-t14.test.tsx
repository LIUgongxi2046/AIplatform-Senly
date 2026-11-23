import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import type { SessionView } from "@senly/contracts/core";
import { ApiAccessPage } from "../../apps/web/src/features/identity/ApiAccessPage";
import { baseContext, renderIdentityScreen } from "./identity-render-harness";

test("T14 接口访问授权只显示API授权并提供申请入口", async (t) => {
  const props = baseContext("T14");
  const { context } = props;
  const session: SessionView = {
    principal: {
      principal_id: context.principal_id,
      display_name: "SIMULATED接口访问员工",
      kind: "EMPLOYEE",
      status: "Active",
    },
    policy_version: context.policy_version,
    current_scope: null,
    memberships: [],
    capabilities: [],
  };
  const { screen, waitFor, requests } = await renderIdentityScreen(
    t,
    <ApiAccessPage {...props} />,
    ({ method, path }) => {
      assert.equal(method, "GET");
      if (path === "/api/v1/session") return { body: session };
      assert.equal(path, "/api/v1/access-grants");
      return {
        body: { items: [], next_cursor: null, as_of: "2026-11-17T00:00:00Z" },
      };
    },
  );
  await waitFor(() => assert.ok(screen.getByText("当前范围没有记录")));
  assert.ok(screen.getByRole("heading", { name: "接口访问授权" }));
  assert.ok(screen.getByRole("button", { name: "申请访问授权" }));
  assert.ok(requests.some(({ path }) => path === "/api/v1/access-grants"));
});

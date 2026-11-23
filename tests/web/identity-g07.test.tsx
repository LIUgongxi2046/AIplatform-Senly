import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { AuthorizationChangeScreen } from "../../apps/web/src/features/identity/IdentityManagementScreens";
import { baseContext, renderIdentityScreen } from "./identity-render-harness";

test("G07 授权变更记录读取资源授权并保留待审批统计", async (t) => {
  const { screen, waitFor, requests } = await renderIdentityScreen(
    t,
    <AuthorizationChangeScreen {...baseContext("G07")} />,
    () => ({
      body: {
        items: [],
        next_cursor: null,
        as_of: "2026-11-17T00:00:00Z",
      },
    }),
  );
  await waitFor(() => assert.ok(screen.getByText("选择一条授权记录")));
  assert.equal(requests[0]?.path, "/api/v1/resource-authorizations");
  assert.ok(screen.getByRole("heading", { name: "授权变更记录" }));
  assert.ok(screen.getAllByText("待审批").length > 0);
});

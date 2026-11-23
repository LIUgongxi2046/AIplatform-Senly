import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { RoleAuthorizationScreen } from "../../apps/web/src/features/identity/IdentityManagementScreens";
import { baseContext, renderIdentityScreen } from "./identity-render-harness";

test("G04 角色授权在无角色时保留授权表单并显示空白状态", async (t) => {
  const { screen, waitFor } = await renderIdentityScreen(
    t,
    <RoleAuthorizationScreen {...baseContext("G04")} />,
    () => ({
      body: {
        items: [],
        next_cursor: null,
        as_of: "2026-11-17T00:00:00Z",
      },
    }),
  );
  await waitFor(() => assert.ok(screen.getByText("没有可授权的角色")));
  assert.ok(screen.getByRole("heading", { level: 1, name: "角色授权" }));
  assert.ok(screen.getByLabelText("变更原因"));
  assert.ok(screen.getByRole("button", { name: "提交授权变更" }));
});

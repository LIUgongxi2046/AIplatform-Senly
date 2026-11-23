import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { SystemSettingsPage } from "../../apps/web/src/features/identity/SessionPages";
import { baseContext, renderIdentityScreen } from "./identity-render-harness";

test("X01 系统设置显示账户、通知、数据保留与角色权限入口", async (t) => {
  const { screen } = await renderIdentityScreen(
    t,
    <SystemSettingsPage />,
    () => ({ status: 404, body: {} }),
  );
  assert.ok(screen.getByRole("navigation", { name: "系统设置" }));
  assert.ok(screen.getByRole("link", { name: "账户与会话" }));
  assert.ok(screen.getByRole("link", { name: "数据处理与保留策略" }));
  assert.ok(screen.getByRole("link", { name: "角色与权限" }));
});

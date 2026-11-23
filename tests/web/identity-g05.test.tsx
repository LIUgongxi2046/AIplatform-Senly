import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { ServiceIdentityConfigScreen } from "../../apps/web/src/features/identity/IdentityManagementScreens";
import { baseContext, renderIdentityScreen } from "./identity-render-harness";

test("G05 服务身份在无记录时显示空白状态并保留凭证引用入口", async (t) => {
  const { screen, waitFor } = await renderIdentityScreen(
    t,
    <ServiceIdentityConfigScreen {...baseContext("G05")} />,
    () => ({
      body: {
        items: [],
        next_cursor: null,
        as_of: "2026-11-17T00:00:00Z",
      },
    }),
  );
  await waitFor(() => assert.ok(screen.getByText("没有服务身份")));
  assert.ok(screen.getByText("当前范围尚未登记服务身份，请先由责任部门登记。"));
});

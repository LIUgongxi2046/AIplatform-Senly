import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { IdentityDirectoryPage } from "../../apps/web/src/features/identity/IdentityDirectoryPage";
import { baseContext, renderIdentityScreen } from "./identity-render-harness";

test("G02 员工与组织在空白结果下显示空白状态和查询条件", async (t) => {
  const { screen, waitFor } = await renderIdentityScreen(
    t,
    <IdentityDirectoryPage {...baseContext("G02")} />,
    () => ({
      body: {
        items: [],
        next_cursor: null,
        as_of: "2026-11-17T00:00:00Z",
      },
    }),
  );
  await waitFor(() => assert.ok(screen.getByText("没有找到相关记录")));
  assert.ok(screen.getByLabelText("搜索记录"));
  assert.ok(screen.getByRole("button", { name: "导出" }));
});

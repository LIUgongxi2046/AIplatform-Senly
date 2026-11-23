import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { MissingPage } from "../../apps/web/src/features/identity/SessionPages";
import { renderIdentityScreen } from "./identity-render-harness";

test("L06 页面不可用提供返回工作台与联系支持", async (t) => {
  const { screen } = await renderIdentityScreen(
    t,
    <MissingPage />,
    () => ({ status: 404, body: {} }),
  );
  assert.ok(screen.getByRole("link", { name: "返回工作台" }));
  assert.ok(screen.getByRole("link", { name: "联系支持" }));
  assert.ok(screen.getByText("请通过工作台导航进入当前可用页面。"));
});

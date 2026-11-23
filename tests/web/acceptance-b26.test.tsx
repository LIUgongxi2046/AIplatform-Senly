import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { AwaitingAcceptancePage } from "../../apps/web/src/features/acceptance/AwaitingAcceptancePage";
import {
  installFetch,
  props,
  renderPage,
  requestView,
} from "./group9-harness.tsx";

const REQUEST = "44444444-4444-4444-8444-444444444444";

test("B26 读取待验收需求并显示验收条件与提交按钮", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith(`/api/v1/opportunities/requests/${REQUEST}`)) {
      return { body: requestView() };
    }
    return undefined;
  });
  await renderPage(
    <AwaitingAcceptancePage {...props(`request=${REQUEST}`, "employee")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("日报跨日退款核对")));
  assert.ok(screen.getByText("验收条件"));
  assert.ok(screen.getByText("正常与异常样例符合业务口径"));
  assert.ok(screen.getByRole("button", { name: "确认验收通过" }));
  assert.ok(screen.getByRole("button", { name: "退回继续修改" }));
  assert.ok(
    calls.some((call) =>
      call.path === `/api/v1/opportunities/requests/${REQUEST}?scope=mine`,
    ),
  );
});

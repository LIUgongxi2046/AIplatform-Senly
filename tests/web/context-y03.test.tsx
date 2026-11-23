import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ContextSelectionPage } from "../../apps/web/src/features/context/ContextSelectionPage";
import {
  contextTargetPage,
  installFetch,
  props,
  renderPage,
} from "./context-harness.tsx";

test("Y03 读取允许对象并展示上下文选择表单", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/context/targets") {
      return { body: contextTargetPage() };
    }
    return undefined;
  });
  await renderPage(<ContextSelectionPage {...props()} />, "/Y03");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("上下文选择")));
  assert.ok(screen.getByText("允许对象"));
  assert.ok(screen.getByText("上下文类型"));
  assert.ok(screen.getByText("使用目的"));
  assert.ok(screen.getByRole("button", { name: "预览内容" }));
  assert.equal(calls[0]?.path, "/api/v1/context/targets");
});

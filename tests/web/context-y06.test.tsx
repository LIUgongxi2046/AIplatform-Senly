import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { CrossWindowConfirmPage } from "../../apps/web/src/features/context/CrossWindowConfirmPage";
import {
  contextGrantView,
  contextTargetPage,
  deviceSession,
  installFetch,
  props,
  renderPage,
} from "./context-harness.tsx";

test("Y06 确认新增窗口范围创建 ContextGrant", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/context/targets") {
      return { body: contextTargetPage() };
    }
    if (call.method === "GET" && call.path === "/api/v1/desktop/session") {
      return { body: deviceSession() };
    }
    if (call.method === "POST" && call.path === "/api/v1/context-grants") {
      return { body: contextGrantView() };
    }
    return undefined;
  });
  await renderPage(<CrossWindowConfirmPage {...props()} />, "/Y06");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("跨窗口范围确认")));
  assert.ok(screen.getByText("原任务"));
  assert.ok(screen.getByText("新增窗口"));
  fireEvent.change(screen.getByLabelText("新增窗口"), {
    target: { value: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" },
  });
  fireEvent.click(screen.getByRole("button", { name: "确认新范围" }));
  await waitFor(() =>
    assert.ok(calls.some((call) => call.method === "POST")),
  );
  const write = calls.find((call) => call.method === "POST");
  assert.equal(write?.path, "/api/v1/context-grants");
  assert.equal(
    ((write?.body as Record<string, unknown>).targets as string[])[0],
    "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  );
});

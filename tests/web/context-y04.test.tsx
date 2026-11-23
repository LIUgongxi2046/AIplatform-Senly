import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ContextPreviewPage } from "../../apps/web/src/features/context/ContextPreviewPage";
import {
  contextGrantView,
  contextTargetPage,
  dataProcessingPolicyView,
  deviceSession,
  installFetch,
  props,
  renderPage,
} from "./context-harness.tsx";

const SEARCH = "target=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa&purpose=%E6%A0%B8%E5%AF%B9%E8%A1%A5%E8%B4%A7%E5%8F%82%E6%95%B0";

test("Y04 预览当前授权并确认授权创建 ContextGrant", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/context/targets") {
      return { body: contextTargetPage() };
    }
    if (
      call.method === "GET" &&
      call.path === "/api/v1/context/data-processing-policy"
    ) {
      return { body: dataProcessingPolicyView() };
    }
    if (call.method === "GET" && call.path === "/api/v1/desktop/session") {
      return { body: deviceSession() };
    }
    if (call.method === "POST" && call.path === "/api/v1/context-grants") {
      return { body: contextGrantView() };
    }
    return undefined;
  });
  await renderPage(<ContextPreviewPage {...props(SEARCH)} />, "/Y04");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("上下文授权预览")));
  assert.ok(screen.getByText("敏感遮挡"));
  assert.ok(screen.getByText("处理区域"));
  fireEvent.click(screen.getByRole("checkbox", { name: /我已核对窗口、用途和范围/ }));
  fireEvent.click(screen.getByRole("button", { name: "确认授权" }));
  await waitFor(() =>
    assert.ok(calls.some((call) => call.method === "POST")),
  );
  const write = calls.find((call) => call.method === "POST");
  assert.equal(write?.path, "/api/v1/context-grants");
  const body = write?.body as Record<string, unknown>;
  assert.deepEqual(body.types, ["window"]);
  assert.equal(
    (body.targets as string[])[0],
    "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  );
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ExecutionPage } from "../../apps/web/src/features/fulfillment/ExecutionPage";
import {
  errorEnvelope,
  executionRecordView,
  installFetch,
  props,
  renderPage,
  submissionView,
} from "./fulfillment-harness.tsx";

test("I08 读取执行记录并展示完整事件链", async () => {
  const calls = installFetch((call) => {
    if (call.path === `/api/v1/fulfillment/submissions/${"41000000-0000-4000-8000-000000000001"}`) {
      return { body: submissionView() };
    }
    if (
      call.path ===
      `/api/v1/fulfillment/submissions/${"41000000-0000-4000-8000-000000000001"}/execution`
    ) {
      return { body: executionRecordView() };
    }
    return undefined;
  });
  await renderPage(
    <ExecutionPage {...props("request=41000000-0000-4000-8000-000000000001")} />,
    "/I08",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "单据执行记录" })));
  assert.ok(
    calls.some((call) =>
      call.path.includes("/execution"),
    ),
  );
  assert.ok(screen.getByText("DO-1107-0248"));
  assert.ok(screen.getByText(/request\.accepted/));
  assert.ok(screen.getByRole("link", { name: "查看回执证据" }));
});

test("I08 结果未知时提交原请求查询", async () => {
  const calls = installFetch((call) => {
    if (call.path === `/api/v1/fulfillment/submissions/${"41000000-0000-4000-8000-000000000001"}`) {
      return {
        body: submissionView({
          state: "Unknown",
          state_label: "结果未知",
          document: null,
          latest_receipt: null,
        }),
      };
    }
    if (
      call.path ===
      `/api/v1/fulfillment/submissions/${"41000000-0000-4000-8000-000000000001"}/execution`
    ) {
      return {
        body: executionRecordView({
          request: submissionView({
            state: "Unknown",
            state_label: "结果未知",
            document: null,
            latest_receipt: null,
          }),
          receipt: null,
        }),
      };
    }
    if (
      call.path ===
      `/api/v1/fulfillment/submissions/${"41000000-0000-4000-8000-000000000001"}/query`
    ) {
      return { body: submissionView({ state: "Accepted", state_label: "已接收" }) };
    }
    return undefined;
  });
  await renderPage(
    <ExecutionPage {...props("request=41000000-0000-4000-8000-000000000001")} />,
    "/I08",
  );
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "单据执行记录" })));
  fireEvent.change(screen.getByPlaceholderText("按原业务键查询，不重新发起写入"), {
    target: { value: "按原业务键查询原请求" },
  });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "查询原请求" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" && call.path.endsWith("/query"),
      ),
    ),
  );
});

test("I08 无权限读取时显示拒绝状态", async () => {
  installFetch(() => ({
    status: 403,
    body: errorEnvelope("FULFILLMENT_SCOPE_DENIED", "当前请求超出授权动作"),
  }));
  await renderPage(
    <ExecutionPage {...props("request=41000000-0000-4000-8000-000000000001")} />,
    "/I08",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前没有访问权限")));
});

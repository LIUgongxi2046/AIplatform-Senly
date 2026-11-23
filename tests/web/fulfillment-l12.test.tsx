import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { PartialCompletionPage } from "../../apps/web/src/features/fulfillment/PartialCompletionPage";
import {
  fulfillmentView,
  installFetch,
  partialCompletionPage,
  props,
  renderPage,
} from "./fulfillment-harness.tsx";

const FULFILLMENT_ID = "43000000-0000-4000-8000-000000000001";

test("L12 读取部分完成履约单并保留责任人", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/partial-completions?")) {
      return {
        body: partialCompletionPage([fulfillmentView()], ["待接收 26 盒", "待处理差异"]),
      };
    }
    return undefined;
  });
  await renderPage(<PartialCompletionPage {...props("")} />, "/L12");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "履约与部分完成核查" })),
  );
  assert.ok(
    calls.some((call) =>
      call.path.startsWith("/api/v1/fulfillment/partial-completions?limit=50"),
    ),
  );
  assert.ok(screen.getByText("部分工作已完成"));
  assert.ok(screen.getAllByText("DO-1107-0248").length > 0);
  assert.ok(screen.getByText(/待接收 26 盒、待处理差异/));
});

test("L12 登记部分完成处理", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/partial-completions?")) {
      return {
        body: partialCompletionPage([fulfillmentView()], ["待接收 26 盒"]),
      };
    }
    if (
      call.path ===
      `/api/v1/fulfillment/partial-completions/${FULFILLMENT_ID}/records`
    ) {
      return {
        body: partialCompletionPage([fulfillmentView()], ["待接收 26 盒"]),
        status: 201,
      };
    }
    return undefined;
  });
  await renderPage(<PartialCompletionPage {...props("")} />, "/L12");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "履约与部分完成核查" })),
  );
  fireEvent.change(
    screen.getByPlaceholderText("填写已核对的数量、差异或需继续处理的事项"),
    { target: { value: "已核对未完成范围并保留责任人" } },
  );
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "登记部分完成处理" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" &&
          call.path ===
            `/api/v1/fulfillment/partial-completions/${FULFILLMENT_ID}/records`,
      ),
    ),
  );
});

test("L12 无部分完成履约单时显示空状态", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/partial-completions?")) {
      return { body: partialCompletionPage([], []) };
    }
    return undefined;
  });
  await renderPage(<PartialCompletionPage {...props("")} />, "/L12");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前范围没有部分完成的履约单。")));
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { DuplicateCheckPage } from "../../apps/web/src/features/fulfillment/DuplicateCheckPage";
import {
  businessObjectPage,
  duplicateCheckView,
  installFetch,
  props,
  renderPage,
  submissionView,
} from "./fulfillment-harness.tsx";

const REQUEST_ID = "41000000-0000-4000-8000-000000000001";

test("L18 读取重复请求核查与业务对象列表", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/business-objects?")) {
      return { body: businessObjectPage([submissionView()]) };
    }
    if (call.path === `/api/v1/fulfillment/duplicate-checks/${REQUEST_ID}`) {
      return { body: duplicateCheckView() };
    }
    return undefined;
  });
  await renderPage(
    <DuplicateCheckPage {...props(`request=${REQUEST_ID}`)} />,
    "/L18",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "重复请求核查", level: 1 })));
  assert.ok(
    calls.some((call) => call.path.startsWith("/api/v1/fulfillment/business-objects?limit=8")),
  );
  assert.ok(
    calls.some((call) => call.path === `/api/v1/fulfillment/duplicate-checks/${REQUEST_ID}`),
  );
  assert.ok(screen.getByText("未发现重复提交"));
  assert.ok(screen.getAllByText("INV-0248").length > 0);
});

test("L18 登记重复请求核查记录", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/business-objects?")) {
      return { body: businessObjectPage([submissionView()]) };
    }
    if (call.path === `/api/v1/fulfillment/duplicate-checks/${REQUEST_ID}`) {
      return { body: duplicateCheckView() };
    }
    if (call.path === `/api/v1/fulfillment/duplicate-checks/${REQUEST_ID}/records`) {
      return { body: duplicateCheckView(), status: 201 };
    }
    return undefined;
  });
  await renderPage(
    <DuplicateCheckPage {...props(`request=${REQUEST_ID}`)} />,
    "/L18",
  );
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "重复请求核查", level: 1 })));
  fireEvent.change(
    screen.getByPlaceholderText("填写核对结果、幂等键或需补充的事项"),
    { target: { value: "核对幂等键与既有单据" } },
  );
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "核查重复请求" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" &&
          call.path === `/api/v1/fulfillment/duplicate-checks/${REQUEST_ID}/records`,
      ),
    ),
  );
});

test("L18 无原请求时禁用核查按钮", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/business-objects?")) {
      return { body: businessObjectPage([], 0) };
    }
    return undefined;
  });
  await renderPage(<DuplicateCheckPage {...props("")} />, "/L18");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "重复请求核查", level: 1 })));
  const button = screen.getByRole("button", { name: "核查重复请求" }) as HTMLButtonElement;
  assert.equal(button.disabled, true);
});

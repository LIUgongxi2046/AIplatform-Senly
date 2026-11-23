import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { BusinessAcceptancePage } from "../../apps/web/src/features/fulfillment/BusinessAcceptancePage";
import {
  businessAcceptanceView,
  installFetch,
  props,
  renderPage,
} from "./fulfillment-harness.tsx";

test("L10 读取业务结果核对并确认接收", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/fulfillment/business-acceptances?")) {
      return { body: businessAcceptanceView() };
    }
    if (call.method === "POST" && call.path === "/api/v1/fulfillment/business-acceptances") {
      return { body: businessAcceptanceView({ can_confirm: false }), status: 201 };
    }
    return undefined;
  });
  await renderPage(
    <BusinessAcceptancePage {...props("run=RUN-1107-0841")} />,
    "/L10",
  );
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "业务结果核对", level: 1 })));
  assert.ok(
    calls.some((call) =>
      call.path.startsWith("/api/v1/fulfillment/business-acceptances?run_ref=RUN-1107-0841"),
    ),
  );
  assert.ok(screen.getByText("INV-0248"));
  assert.ok(screen.getAllByText("尚未取得").length > 0);

  fireEvent.change(
    screen.getByPlaceholderText("填写核对结果、接收记录或需补充的事项"),
    { target: { value: "原系统与接收人记录一致" } },
  );
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "确认业务接收" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" &&
          call.path === "/api/v1/fulfillment/business-acceptances",
      ),
    ),
  );
});

test("L10 缺少任务编号时显示错误状态", async () => {
  await renderPage(<BusinessAcceptancePage {...props("")} />, "/L10");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("缺少任务编号")));
});

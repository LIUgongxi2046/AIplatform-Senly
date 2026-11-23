import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { FulfillmentDetailPage } from "../../apps/web/src/features/fulfillment/FulfillmentDetailPage";
import {
  fulfillmentPage,
  fulfillmentView,
  installFetch,
  props,
  renderPage,
} from "./fulfillment-harness.tsx";

test("I11 读取履约详情与差异记录", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/fulfillments?")) {
      return { body: fulfillmentPage([fulfillmentView()]) };
    }
    return undefined;
  });
  await renderPage(
    <FulfillmentDetailPage {...props("fulfillment=DO-1107-0248")} />,
    "/I11",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "履约详情" })));
  assert.ok(
    calls.some((call) =>
      call.path.startsWith("/api/v1/fulfillment/fulfillments?query=DO-1107-0248"),
    ),
  );
  assert.ok(screen.getAllByText("DO-1107-0248").length > 0);
  assert.ok(screen.getByText("广州中心仓"));
  assert.ok(screen.getByText("DIFF-1107-0001"));
  assert.ok(screen.getByText("数量差异"));
  assert.ok(screen.getByRole("link", { name: "记录签收或差异" }));
});

test("I11 履约单已终止时禁止登记签收", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/fulfillments?")) {
      return {
        body: fulfillmentPage([
          fulfillmentView({
            status: "Completed",
            status_label: "已完成",
            can_receive: false,
            can_apply_difference: false,
            differences: [],
          }),
        ]),
      };
    }
    return undefined;
  });
  await renderPage(
    <FulfillmentDetailPage {...props("fulfillment=DO-1107-0248")} />,
    "/I11",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(
      screen.getByText("当前履约单已经终止，不能登记新的签收或差异。"),
    ),
  );
});

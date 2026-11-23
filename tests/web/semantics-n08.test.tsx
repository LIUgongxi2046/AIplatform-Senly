import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { MetricDefinitionPage } from "../../apps/web/src/features/semantics/MetricDefinitionPage";
import {
  installFetch,
  metricView,
  props,
  renderPage,
} from "./semantics-harness.tsx";

test("N08 读取指标定义表单", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/semantics/metrics/")) {
      return { body: metricView() };
    }
    return undefined;
  });
  await renderPage(
    <MetricDefinitionPage {...props(`definition=${metricView().metric_id}`)} />,
    "/N08?definition=55000000-0000-4000-8000-000000000001",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "指标定义" })),
  );
  assert.ok(
    calls.some((call) =>
      call.path.startsWith("/api/v1/semantics/metrics/55000000-0000-4000-8000-000000000001"),
    ),
  );
  assert.ok(screen.getByDisplayValue("净销售额"));
  assert.ok(screen.getByDisplayValue("net_sales"));
  assert.ok(screen.getByDisplayValue("sales_received - completed_refunds"));
  assert.ok(screen.getByDisplayValue("元"));
});

test("N08 读取失败显示错误状态", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/semantics/metrics/")) {
      return { status: 404, body: { code: "SEMANTICS_RESOURCE_UNAVAILABLE", message: "没有对应指标定义", request_id: "12121212-1212-4212-8212-121212121212", recovery_action: "READ_CURRENT", retryable: false, related_refs: [] } };
    }
    return undefined;
  });
  await renderPage(
    <MetricDefinitionPage {...props("definition=55000000-0000-4000-8000-000000000001")} />,
    "/N08",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("没有对应指标定义")));
});

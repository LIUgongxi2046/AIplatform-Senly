import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { AnalysisReportPage } from "../../apps/web/src/features/operations/AnalysisReportPage";
import {
  errorEnvelope,
  installFetch,
  props,
  renderPage,
  reportView,
} from "./operations-harness.tsx";

test("E01 按组织与周期查询指标并展示真实来源版本", async () => {
  const calls = installFetch((call) => {
    if (call.method === "POST" && call.path === "/api/v1/metrics/query") {
      return { body: reportView() };
    }
    return undefined;
  });
  await renderPage(<AnalysisReportPage {...props()} />, "/E01");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getAllByText("净销售额")));
  assert.equal(calls[0]?.method, "POST");
  assert.equal(calls[0]?.path, "/api/v1/metrics/query");
  const body = calls[0]?.body as Record<string, unknown>;
  assert.equal(body.scope_label, "广东运营中心");
  assert.equal(body.from_date, "2026-11-01");
  assert.equal(body.to_date, "2026-11-07");
  assert.deepEqual(body.metric_codes, [
    "net_sales",
    "orders",
    "average_order_value",
    "gross_margin",
  ]);
  assert.ok(screen.getAllByText("广州天河体育西店").length > 0);
  assert.ok(screen.getByText("+12.4%"));
  assert.ok(screen.getByText(/281,740/));
  assert.ok(screen.getByLabelText(/净销售额（元）/));
  assert.ok(screen.getByText(/指标版本 v1.6/));
});

test("E01 修改日期后重新查询并校验结束日期", async () => {
  const calls = installFetch(() => ({ body: reportView() }));
  await renderPage(<AnalysisReportPage {...props()} />, "/E01");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getAllByText("净销售额")));
  fireEvent.change(screen.getByLabelText("开始日期"), {
    target: { value: "2026-11-03" },
  });
  fireEvent.click(screen.getByRole("button", { name: "查询指标" }));
  await waitFor(() => assert.equal(calls.length, 2));
  assert.equal(
    (calls[1]?.body as Record<string, unknown>).from_date,
    "2026-11-03",
  );
  fireEvent.change(screen.getByLabelText("结束日期"), {
    target: { value: "2026-11-02" },
  });
  fireEvent.click(screen.getByRole("button", { name: "查询指标" }));
  await waitFor(() =>
    assert.ok(screen.getByText("结束日期应晚于开始日期")),
  );
  assert.equal(calls.length, 2);
});

test("E01 无权限显示拒绝状态并保留错误信息", async () => {
  installFetch(() => ({
    status: 403,
    body: errorEnvelope("METRIC_SCOPE_DENIED", "当前范围无权读取该门店"),
  }));
  await renderPage(<AnalysisReportPage {...props()} />, "/E01");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText("当前没有访问权限")),
  );
  assert.ok(screen.getByText("当前范围无权读取该门店"));
});

test("E01 数据过期时停止结论并显示缺口", async () => {
  installFetch(() => ({
    body: reportView({
      quality_state: "Stale",
      quality_label: "数据过期",
      missing_reason: "所选周期超过已核查数据水位",
      conclusion_allowed: false,
      can_create_issue: false,
    }),
  }));
  await renderPage(<AnalysisReportPage {...props()} />, "/E01");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText(/数据过期：所选周期超过已核查数据水位/)),
  );
});

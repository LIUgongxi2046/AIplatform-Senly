import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { MetricDetailPage } from "../../apps/web/src/features/operations/MetricDetailPage";
import {
  detailView,
  errorEnvelope,
  installFetch,
  props,
  renderPage,
} from "./operations-harness.tsx";

test("E02 读取指标定义并展示公式、版本与数据依据", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/metrics/net_sales")) {
      return { body: detailView() };
    }
    return undefined;
  });
  await renderPage(
    <MetricDetailPage
      {...props("query=78000000-0000-4000-8000-000000000001&metric=net_sales")}
    />,
    "/E02",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("广东运营中心 · 净销售额")));
  assert.match(calls[0]?.path ?? "", /^\/api\/v1\/metrics\/net_sales\?query=/);
  assert.ok(screen.getByText("销售实收金额 − 已完成退款金额"));
  assert.ok(screen.getByText("v1.6"));
  assert.ok(screen.getByText("ERP 销售结算"));
  assert.ok(screen.getByText("已核查"));
  assert.ok(screen.getByText(/查询 78000000/));
  const issue = screen.getByRole("link", { name: "登记经营问题" });
  assert.match(
    issue.getAttribute("href") ?? "",
    /^\/E03\?query=78000000-0000-4000-8000-000000000001&metric=net_sales$/,
  );
});

test("E02 按门店核对当前值并保留关联事项入口", async () => {
  installFetch(() => ({ body: detailView() }));
  await renderPage(
    <MetricDetailPage
      {...props(
        "query=78000000-0000-4000-8000-000000000001&metric=net_sales&store=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      )}
    />,
    "/E02",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("广东运营中心 · 净销售额")));
  assert.ok(screen.getByText("86,420 元"));
  assert.ok(screen.getByText("广州天河体育西店"));
});

test("E02 读取失败显示错误状态", async () => {
  installFetch(() => ({
    status: 403,
    body: errorEnvelope("OPERATIONS_SCOPE_DENIED", "当前请求超出授权动作"),
  }));
  await renderPage(<MetricDetailPage {...props("metric=net_sales")} />, "/E02");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前没有访问权限")));
  assert.ok(screen.getByText("当前请求超出授权动作"));
});

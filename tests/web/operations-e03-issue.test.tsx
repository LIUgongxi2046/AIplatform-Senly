import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { AnalysisIssuePage } from "../../apps/web/src/features/operations/AnalysisIssuePage";
import {
  detailView,
  errorEnvelope,
  installFetch,
  issueView,
  props,
  renderPage,
  session,
} from "./operations-harness.tsx";

const SEARCH = "query=78000000-0000-4000-8000-000000000001&metric=net_sales";

test("E03 创建事项绑定查询、证据、责任人与期限", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/metrics/net_sales")) {
      return { body: detailView() };
    }
    if (call.path === "/api/v1/session") return { body: session() };
    if (call.path === "/api/v1/analysis/issues") return { body: issueView() };
    return undefined;
  });
  await renderPage(<AnalysisIssuePage {...props(SEARCH)} />, "/E03");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("button", { name: "创建事项" })),
  );
  assert.ok(screen.getByText("SIMULATED员工"));
  const evidence = screen.getByLabelText("分析证据") as HTMLInputElement;
  assert.match(evidence.value, /^REPORT-/);
  fireEvent.click(screen.getByRole("button", { name: "创建事项" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" && call.path === "/api/v1/analysis/issues",
      ),
    ),
  );
  const create = calls.find((call) => call.path === "/api/v1/analysis/issues");
  const body = create?.body as Record<string, unknown>;
  assert.equal(body.query_id, "78000000-0000-4000-8000-000000000001");
  assert.equal(body.metric_code, "net_sales");
  assert.equal(body.metric_version, "v1.6");
  assert.equal(body.owner_id, "11111111-1111-4111-8111-111111111111");
  assert.equal(body.priority, "高");
  assert.deepEqual(body.verification_materials, [
    "销售结算",
    "退款完成时点",
    "库存缺货快照",
  ]);
  assert.match(String(body.due_date), /^\d{4}-\d{2}-\d{2}$/);
});

test("E03 缺少查询记录时不提交并显示明确原因", async () => {
  installFetch(() => ({ body: detailView() }));
  await renderPage(<AnalysisIssuePage {...props("")} />, "/E03");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("读取失败")));
  assert.ok(screen.getByText("缺少指标查询记录"));
});

test("E03 数据水位阻止结论时显示服务端拒绝", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/metrics/net_sales")) {
      return { body: detailView() };
    }
    if (call.path === "/api/v1/session") return { body: session() };
    return {
      status: 409,
      body: errorEnvelope(
        "METRIC_CONCLUSION_BLOCKED",
        "当前数据水位或质量不允许建立基于当前结论的事项",
      ),
    };
  });
  await renderPage(<AnalysisIssuePage {...props(SEARCH)} />, "/E03");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("button", { name: "创建事项" })),
  );
  fireEvent.click(screen.getByRole("button", { name: "创建事项" }));
  await waitFor(() =>
    assert.ok(
      screen.getByText("当前数据水位或质量不允许建立基于当前结论的事项"),
    ),
  );
});

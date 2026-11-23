import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { FinanceCheckPage } from "../../apps/web/src/features/cases/FinanceCheckPage";
import {
  baseCase,
  baseWorkbench,
  caseId,
  context,
  financeProfile,
  makeApi,
  renderCasesPage,
} from "./cases-harness";

test("B19 财务差异核查显示账单差异和服务端计算金额", async (t) => {
  const api = makeApi();
  const view = await renderCasesPage(
    <FinanceCheckPage
      context={context}
      api={api}
      params={new URLSearchParams({ case: caseId })}
      workbench="employee"
    />,
    (url) => {
      if (url.pathname === "/api/v1/cases")
        return {
          items: [baseCase()],
          next_cursor: null,
          as_of: "2026-11-17T00:00:00Z",
        };
      if (url.pathname === `/api/v1/cases/${caseId}/workbench`)
        return baseWorkbench(financeProfile());
      throw new Error("未登记的测试请求 " + url.pathname);
    },
    `/B19?case=${caseId}`,
  );
  t.after(view.close);
  assert.ok((await view.screen.findAllByText("创建差异事项")).length > 0);
  assert.ok(view.screen.getAllByText("BILL-202610-086").length > 0);
  assert.ok(view.screen.getAllByText("220.00").length > 0);
  assert.ok(view.screen.getAllByText("通过").length > 0);
});

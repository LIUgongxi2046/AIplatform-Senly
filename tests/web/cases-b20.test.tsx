import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { FinanceDisposalPage } from "../../apps/web/src/features/cases/FinanceDisposalPage";
import {
  baseCase,
  baseWorkbench,
  caseId,
  context,
  financeProfile,
  makeApi,
  renderCasesPage,
} from "./cases-harness";

test("B20 财务差异处置显示原审批和核对边界", async (t) => {
  const api = makeApi();
  const view = await renderCasesPage(
    <FinanceDisposalPage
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
    `/B20?case=${caseId}`,
  );
  t.after(view.close);
  assert.ok((await view.screen.findAllByText("确认核对结果")).length > 0);
  assert.ok(view.screen.getAllByText("FIN-APP-1107-028").length > 0);
  assert.ok(view.screen.getAllByText(/本账期/).length > 0);
  assert.ok(view.screen.getByText("核对：运费凭证"));
});

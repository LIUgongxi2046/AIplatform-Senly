import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { CaseInvestigationPage } from "../../apps/web/src/features/cases/CaseInvestigationPage";
import {
  baseWorkbench,
  caseId,
  context,
  investigationProfile,
  makeApi,
  renderCasesPage,
} from "./cases-harness";

test("C11 事项调查按事项读取工作台并显示调查决定表单", async (t) => {
  const api = makeApi();
  const view = await renderCasesPage(
    <CaseInvestigationPage
      context={context}
      api={api}
      params={new URLSearchParams({ case: caseId })}
      workbench="employee"
    />,
    (url) =>
      url.pathname === `/api/v1/cases/${caseId}/workbench`
        ? baseWorkbench(investigationProfile())
        : (() => {
            throw new Error("未登记的测试请求 " + url.pathname);
          })(),
    `/C11?case=${caseId}`,
  );
  t.after(view.close);
  assert.ok(
    (await view.screen.findAllByText("记录调查决定", {}, { timeout: 10000 }))
      .length > 0,
  );
  assert.ok(view.screen.getAllByText("运输节点更新延迟").length > 0);
  assert.ok(view.screen.getAllByText("订单 ORD-1106-24816").length > 0);
  assert.ok(view.screen.getByLabelText("处理依据"));
  assert.ok(view.screen.getByLabelText(/已核对当前对象/));
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { CountersignPage } from "../../apps/web/src/features/cases/CountersignPage";
import {
  baseCase,
  baseWorkbench,
  caseId,
  context,
  legalProfile,
  makeApi,
  renderCasesPage,
} from "./cases-harness";

test("B24 会签与材料接收显示会签通过与接收入口", async (t) => {
  const api = makeApi();
  const view = await renderCasesPage(
    <CountersignPage
      context={context}
      api={api}
      params={new URLSearchParams({ case: caseId })}
      workbench="employee"
    />,
    (url) => {
      if (url.pathname === "/api/v1/cases")
        return {
          items: [
            baseCase({
              case_type: "legal_material",
              title: "年度服务合同续签材料",
            }),
          ],
          next_cursor: null,
          as_of: "2026-11-17T00:00:00Z",
        };
      if (url.pathname === `/api/v1/cases/${caseId}/workbench`)
        return baseWorkbench(legalProfile());
      throw new Error("未登记的测试请求 " + url.pathname);
    },
    `/B24?case=${caseId}`,
  );
  t.after(view.close);
  assert.ok(await view.screen.findByText("接收材料"));
  assert.ok(view.screen.getByText("会签与签署记录"));
  assert.ok(view.screen.getAllByText("会签通过").length > 0);
  assert.ok(view.screen.getByRole("button", { name: "记录会签" }));
});

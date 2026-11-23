import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { LegalMaterialPage } from "../../apps/web/src/features/cases/LegalMaterialPage";
import {
  baseCase,
  baseWorkbench,
  caseId,
  context,
  legalProfile,
  makeApi,
  renderCasesPage,
} from "./cases-harness";

test("B23 法务行政材料显示条款证据与正文编辑", async (t) => {
  const api = makeApi();
  const view = await renderCasesPage(
    <LegalMaterialPage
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
    `/B23?case=${caseId}`,
  );
  t.after(view.close);
  assert.ok((await view.screen.findAllByText("提交专业复核")).length > 0);
  assert.ok(view.screen.getByText("Markdown 工作空间"));
  assert.ok(view.screen.getAllByText("第 4 条、第 8 条、第 12 条").length > 0);
  assert.ok(view.screen.getByRole("button", { name: "保存正文" }));
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { HrProgressPage } from "../../apps/web/src/features/cases/HrProgressPage";
import {
  baseCase,
  baseWorkbench,
  caseId,
  context,
  hrProfile,
  makeApi,
  renderCasesPage,
} from "./cases-harness";

test("B22 人事服务进度显示原流程编号与处理阶段", async (t) => {
  const api = makeApi();
  const view = await renderCasesPage(
    <HrProgressPage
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
              case_type: "hr_service",
              title: "在职证明 · 李晓晴",
            }),
          ],
          next_cursor: null,
          as_of: "2026-11-17T00:00:00Z",
        };
      if (url.pathname === `/api/v1/cases/${caseId}/workbench`)
        return baseWorkbench(hrProfile());
      throw new Error("未登记的测试请求 " + url.pathname);
    },
    `/B22?case=${caseId}`,
  );
  t.after(view.close);
  assert.ok(await view.screen.findByText("接收结果"));
  assert.ok(view.screen.getAllByText("HR-1107-026").length > 0);
  assert.ok(view.screen.getAllByText("主管处理").length > 0);
  assert.ok(view.screen.getByText("登记原人事流程进度"));
});

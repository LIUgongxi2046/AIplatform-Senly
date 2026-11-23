import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { HandoffReceiptPage } from "../../apps/web/src/features/cases/HandoffReceiptPage";
import {
  baseHandoff,
  baseWorkbench,
  caseId,
  context,
  handoffId,
  investigationProfile,
  makeApi,
  renderCasesPage,
} from "./cases-harness";

test("C13 交接回执显示他已接收并保留原事项", async (t) => {
  const api = makeApi();
  const accepted = baseHandoff({
    status: "Accepted",
    received_at: "2026-11-17T02:00:00Z",
    decision_ref: "00000000-0000-4000-8000-000000000090",
  });
  const view = await renderCasesPage(
    <HandoffReceiptPage
      context={context}
      api={api}
      params={new URLSearchParams({ handoff: handoffId, case: caseId })}
      workbench="employee"
    />,
    (url) => {
      if (url.pathname === `/api/v1/handoffs/${handoffId}`) return accepted;
      if (url.pathname === `/api/v1/cases/${caseId}/workbench`)
        return baseWorkbench(investigationProfile(), { handoffs: [accepted] });
      throw new Error("未登记的测试请求 " + url.pathname);
    },
    `/C13?handoff=${handoffId}&case=${caseId}`,
  );
  t.after(view.close);
  assert.ok(await view.screen.findByText("他已接收当前交接，回执已经确认"));
  assert.ok((await view.screen.findAllByText("已接收")).length > 0);
  assert.ok((await view.screen.findAllByText("交接编号")).length > 0);
});

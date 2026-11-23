import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { CasesDirectoryPage } from "../../apps/web/src/features/cases/CasesDirectoryPage";
import {
  baseCase,
  baseHandoff,
  context,
  makeApi,
  renderCasesPage,
} from "./cases-harness";

test("C10 运营事项显示服务端事项与交接记录", async (t) => {
  const api = makeApi();
  const view = await renderCasesPage(
    <CasesDirectoryPage
      context={context}
      api={api}
      params={new URLSearchParams()}
      workbench="employee"
    />,
    (url) => {
      if (url.pathname === "/api/v1/cases")
        return {
          items: [baseCase()],
          next_cursor: null,
          as_of: "2026-11-17T00:00:00Z",
        };
      if (url.pathname === "/api/v1/handoffs")
        return {
          items: [baseHandoff()],
          next_cursor: null,
          as_of: "2026-11-17T00:00:00Z",
        };
      throw new Error("未登记的测试请求 " + url.pathname);
    },
  );
  t.after(view.close);
  assert.ok(await view.screen.findByText("重复扣款财务核对"));
  assert.ok(
    (await view.screen.findAllByText("需要物流岗位核查运输状态")).length > 0,
  );
  assert.ok(view.screen.getByRole("tab", { name: "处理中" }));
  assert.ok(view.screen.getAllByText("打开事项").length > 0);
  assert.ok((await view.screen.findAllByText("High")).length > 0);
});

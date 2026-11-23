import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { BudgetDecisionPage } from "../../apps/web/src/features/model_gateway/UsagePages";
import {
  adjustmentFixture,
  api,
  context,
  id,
  mount,
  params,
  scopeFixture,
  startServer,
} from "./model-test-harness";

test("L13 预算额度处理读取待审批申请并保留预算版本", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === "/api/v1/budget-adjustments") {
      respond({
        items: [adjustmentFixture()],
        next_cursor: null,
        as_of: "2026-01-01T00:00:00Z",
      });
      return true;
    }
    if (request.path === "/api/v1/budget-scopes") {
      respond({
        items: [scopeFixture()],
        next_cursor: null,
        as_of: "2026-01-01T00:00:00Z",
      });
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <BudgetDecisionPage
      api={api()}
      context={context("L13")}
      params={params()}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText(id(45), {}, { timeout: 15000 });
  assert.ok(mounted.screen.getByText("待处理预算申请"));
  assert.ok(mounted.screen.getByText("Pending"));
});

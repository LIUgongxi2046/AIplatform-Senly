import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { BudgetConfigPage } from "../../apps/web/src/features/model_gateway/UsagePages";
import {
  api,
  context,
  id,
  mount,
  params,
  scopeFixture,
  startServer,
} from "./model-test-harness";

test("U05 预算配置读取批准额度、预占与结算", async (t) => {
  const server = await startServer((request, respond) => {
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
    <BudgetConfigPage
      api={api()}
      context={context("U05")}
      params={params()}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText(
    "CNY 20000.00000000",
    {},
    { timeout: 15000 },
  );
  assert.ok(mounted.screen.getByText(id(40)));
  assert.ok(mounted.screen.getByRole("button", { name: "提交预算复核" }));
});

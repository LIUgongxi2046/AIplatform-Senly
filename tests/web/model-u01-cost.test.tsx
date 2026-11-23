import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { TokenCostPage } from "../../apps/web/src/features/model_gateway/UsagePages";
import {
  api,
  context,
  id,
  mount,
  params,
  startServer,
} from "./model-test-harness";

test("U01 Token与成本读取真实计量汇总与调用记录", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === "/api/v1/usage/summary") {
      respond({
        items: [
          {
            application_id: id(62),
            calls: 2,
            input_tokens: "120",
            output_tokens: "30",
            cache_read_tokens: "10",
            confirmed_amount: "1.25",
            reserved_amount: "0.50",
            unknown_calls: 1,
            pending_calls: 0,
            currency: "CNY",
          },
        ],
        as_of: "2026-01-01T00:00:00Z",
      });
      return true;
    }
    if (request.path === "/api/v1/usage/calls") {
      respond({
        items: [],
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
    <TokenCostPage
      api={api()}
      context={context("U01")}
      params={params()}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText(
    "应用费用明细",
    {},
    { timeout: 15000 },
  );
  const amounts = await mounted.screen.findAllByText(
    "CNY 1.25",
    {},
    { timeout: 15000 },
  );
  assert.ok(amounts.length > 0);
  assert.ok(
    server.requests.some((request) => request.path === "/api/v1/usage/summary"),
  );
});

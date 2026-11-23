import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ModelAccessPage } from "../../apps/web/src/features/model_gateway/UsagePages";
import {
  accessFixture,
  api,
  context,
  id,
  mount,
  params,
  startServer,
} from "./model-test-harness";

test("M12 模型调用授权列出待审批记录与申请入口", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === "/api/v1/model-access") {
      respond({
        items: [accessFixture()],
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
    <ModelAccessPage
      api={api()}
      context={context("M12")}
      params={params({ model: id(6) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText(id(60), {}, { timeout: 15000 });
  assert.ok(mounted.screen.getByText("授权记录"));
  assert.ok(mounted.screen.getByRole("button", { name: "申请访问授权" }));
  assert.ok(
    server.requests.some(
      (request) =>
        request.path === "/api/v1/model-access" &&
        request.search.includes(`model_id=${id(6)}`),
    ),
  );
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import ModelDirectoryPage from "../../apps/web/src/features/model_gateway/ModelDirectoryPage";
import {
  api,
  context,
  id,
  modelFixture,
  mount,
  params,
  startServer,
  usageFixture,
} from "./model-test-harness";

test("M01 模型服务读取真实模型目录与计量汇总", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === "/api/v1/models") {
      respond({
        items: [modelFixture()],
        next_cursor: null,
        as_of: "2026-01-01T00:00:00Z",
      });
      return true;
    }
    if (request.path === "/api/v1/usage/models/summary") {
      respond([usageFixture()]);
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <ModelDirectoryPage
      api={api()}
      context={context("M01")}
      params={params()}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText("SIMULATED模型服务", {}, { timeout: 15000 });
  assert.ok(mounted.screen.getByText("最近 24 小时"));
  assert.ok(
    server.requests.some(
      (request) => request.path === "/api/v1/usage/models/summary",
    ),
  );
  assert.equal(id(6).length, 36);
});

test("M01 计量读取失败时模型行显示未知", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === "/api/v1/models") {
      respond({ items: [modelFixture()], next_cursor: null, as_of: "2026-01-01T00:00:00Z" });
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(server.origin, <ModelDirectoryPage api={api()} context={context("M01")} params={params()} workbench="developer" />);
  t.after(mounted.cleanup);
  const model = await mounted.screen.findByText("SIMULATED模型服务");
  const row = model.closest("tr");
  assert.ok(row);
  assert.equal(row.textContent?.includes("CNY 0.00"), false);
  assert.equal(row.cells[3].textContent?.includes("—"), true);
});

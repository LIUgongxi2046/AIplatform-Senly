import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import ModelDetailPage from "../../apps/web/src/features/model_gateway/ModelDetailPage";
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

test("M04 模型详情读取配置、计量与导航动作", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === `/api/v1/models/${id(6)}`) {
      respond(modelFixture());
      return true;
    }
    if (request.path === `/api/v1/usage/models/${id(6)}/summary`) {
      respond(usageFixture());
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <ModelDetailPage
      api={api()}
      context={context("M04")}
      params={params({ model: id(6) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByRole("heading", { name: "SIMULATED模型服务" });
  assert.ok(mounted.screen.getByText("SIMULATED提供方"));
  assert.ok(mounted.screen.getByRole("link", { name: "模型退出" }));
});

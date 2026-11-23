import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ModelEnablePage } from "../../apps/web/src/features/model_gateway/ManagementPages";
import {
  api,
  context,
  id,
  modelFixture,
  mount,
  params,
  startServer,
} from "./model-test-harness";

test("M05 启用与版本更新读取当前配置与验证记录", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === `/api/v1/models/${id(6)}`) {
      respond(modelFixture());
      return true;
    }
    if (request.path === `/api/v1/models/${id(6)}/verifications`) {
      respond([]);
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <ModelEnablePage
      api={api()}
      context={context("M05")}
      params={params({ model: id(6) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText("新配置版本", {}, { timeout: 15000 });
  assert.ok(mounted.screen.getByRole("button", { name: "保存新配置版本" }));
  assert.ok(mounted.screen.getByRole("button", { name: "确认启用" }));
});

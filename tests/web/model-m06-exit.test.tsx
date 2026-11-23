import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ModelExitPage } from "../../apps/web/src/features/model_gateway/ManagementPages";
import {
  api,
  context,
  id,
  modelFixture,
  mount,
  params,
  startServer,
} from "./model-test-harness";

test("M06 模型退出展示存量边界与生效日期", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === `/api/v1/models/${id(6)}`) {
      respond(modelFixture());
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <ModelExitPage
      api={api()}
      context={context("M06")}
      params={params({ model: id(6) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText(
    "存量与生效边界",
    {},
    { timeout: 15000 },
  );
  assert.ok(mounted.screen.getByLabelText("生效日期"));
  assert.ok(mounted.screen.getByRole("button", { name: "确认退出" }));
});

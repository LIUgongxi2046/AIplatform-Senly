import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ModelDisablePage } from "../../apps/web/src/features/model_gateway/ManagementPages";
import {
  api,
  context,
  id,
  modelFixture,
  mount,
  params,
  startServer,
} from "./model-test-harness";

test("M07 紧急停用展示影响范围并要求确认", async (t) => {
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
    <ModelDisablePage
      api={api()}
      context={context("M07")}
      params={params({ model: id(6) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText("停用影响", {}, { timeout: 15000 });
  assert.ok(mounted.screen.getByRole("button", { name: "确认停用" }));
});

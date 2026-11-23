import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ModelRegistrationPage } from "../../apps/web/src/features/model_gateway/ManagementPages";
import {
  api,
  context,
  mount,
  id,
  modelFixture,
  params,
  startServer,
} from "./model-test-harness";

test("M02 模型登记渲染完整登记表单", async (t) => {
  const server = await startServer(() => false);
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <ModelRegistrationPage
      api={api()}
      context={context("M02")}
      params={params()}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText("登记新模型", {}, { timeout: 15000 });
  assert.ok(mounted.screen.getByLabelText("模型名称"));
  assert.ok(mounted.screen.getByRole("button", { name: "保存登记" }));
});

test("M02 按模型参数读取当前登记", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === `/api/v1/models/${id(6)}`) {
      respond(
        request.method === "PATCH"
          ? { ...modelFixture(), name: "SIMULATED修改模型", version: "2" }
          : modelFixture(),
      );
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <ModelRegistrationPage
      api={api()}
      context={context("M02")}
      params={params({ model: id(6) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByDisplayValue("SIMULATED模型服务");
  assert.ok(mounted.screen.getByText("当前对象"));
  mounted.fireEvent.change(mounted.screen.getByLabelText("模型名称"), {
    target: { value: "SIMULATED修改模型" },
  });
  mounted.fireEvent.click(
    mounted.screen.getByRole("button", { name: "保存登记" }),
  );
  await mounted.waitFor(() =>
    assert.ok(server.requests.some((request) => request.method === "PATCH")),
  );
  const update = server.requests.find((request) => request.method === "PATCH");
  assert.equal((update?.body as { name: string }).name, "SIMULATED修改模型");
});

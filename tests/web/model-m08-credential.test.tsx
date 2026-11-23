import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { CredentialRotationPage } from "../../apps/web/src/features/model_gateway/ManagementPages";
import {
  api,
  context,
  id,
  modelFixture,
  mount,
  params,
  rotationFixture,
  startServer,
} from "./model-test-harness";

test("M08 凭证轮换读取当前对象与轮换记录", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === `/api/v1/models/${id(6)}`) {
      respond(modelFixture());
      return true;
    }
    if (request.path === `/api/v1/models/${id(6)}/credential-rotations`) {
      respond({
        items: [rotationFixture()],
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
    <CredentialRotationPage
      api={api()}
      context={context("M08")}
      params={params({ model: id(6) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText("secret-v202611", {}, { timeout: 15000 });
  assert.ok(mounted.screen.getByRole("button", { name: "发起轮换" }));
  assert.ok(mounted.screen.getByText("当前对象"));
});

test("M08 按凭证引用展示所有当前可读的关联模型", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === "/api/v1/models") {
      const cursor = new URLSearchParams(request.search).get("cursor");
      respond({
        items: cursor
          ? [{ ...modelFixture("第二个模型"), model_id: id(22) }]
          : [modelFixture(), { ...modelFixture("其他凭证"), model_id: id(23), definition: { ...modelFixture().definition, credential_ref: id(24) } }],
        next_cursor: cursor ? null : "next",
        as_of: "2026-01-01T00:00:00Z",
      });
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(server.origin, <CredentialRotationPage api={api()} context={context("M08")} params={params({ credential_ref: id(9) })} workbench="developer" />);
  t.after(mounted.cleanup);
  await mounted.screen.findByText("第二个模型", {}, { timeout: 15000 });
  assert.ok(mounted.screen.getByText("SIMULATED模型服务"));
  assert.equal(mounted.screen.queryByText("其他凭证"), null);
});

test("M08 显示无匹配，刷新后读取当前授权", async (t) => {
  let visible = true;
  const server = await startServer((request, respond) => {
    if (request.path !== "/api/v1/models") return false;
    respond({ items: visible ? [modelFixture()] : [], next_cursor: null, as_of: "2026-01-01T00:00:00Z" });
    return true;
  });
  t.after(server.cleanup);
  const mounted = await mount(server.origin, <CredentialRotationPage api={api()} context={context("M08")} params={params({ credential_ref: id(9) })} workbench="developer" />);
  t.after(mounted.cleanup);
  await mounted.screen.findByText("SIMULATED模型服务");
  visible = false;
  mounted.fireEvent.click(mounted.screen.getByRole("button", { name: "刷新关联模型" }));
  await mounted.screen.findByText("当前没有可读取的关联模型。");
  assert.equal(mounted.screen.queryByText("SIMULATED模型服务"), null);
});

test("M08 重复游标终止读取并显示错误", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path !== "/api/v1/models") return false;
    respond({ items: [modelFixture()], next_cursor: "repeat", as_of: "2026-01-01T00:00:00Z" });
    return true;
  });
  t.after(server.cleanup);
  const mounted = await mount(server.origin, <CredentialRotationPage api={api()} context={context("M08")} params={params({ credential_ref: id(9) })} workbench="developer" />);
  t.after(mounted.cleanup);
  await mounted.screen.findByText(/模型目录游标重复/);
  assert.equal(server.requests.length, 2);
  assert.equal(mounted.screen.queryByText("SIMULATED模型服务"), null);
});

test("M08 模型读取被拒绝时不显示轮换内容", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path !== `/api/v1/models/${id(6)}`) return false;
    respond({ code: "ACCESS_DENIED", message: "无权读取", request_id: id(30), recovery_action: "READ_CURRENT", retryable: false, related_refs: [] }, 403);
    return true;
  });
  t.after(server.cleanup);
  const mounted = await mount(server.origin, <CredentialRotationPage api={api()} context={context("M08")} params={params({ credential_ref: id(9), model: id(6) })} workbench="developer" />);
  t.after(mounted.cleanup);
  await mounted.screen.findByText(/403|无权/);
  assert.equal(mounted.screen.queryByText("当前对象"), null);
  assert.equal(server.requests.some((request) => request.path.endsWith("credential-rotations")), false);
});

test("M08 拒绝其他组织的模型目录记录", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path !== "/api/v1/models") return false;
    respond({ items: [{ ...modelFixture(), organization_id: id(40) }], next_cursor: null, as_of: "2026-01-01T00:00:00Z" });
    return true;
  });
  t.after(server.cleanup);
  const mounted = await mount(server.origin, <CredentialRotationPage api={api()} context={context("M08")} params={params({ credential_ref: id(9) })} workbench="developer" />);
  t.after(mounted.cleanup);
  await mounted.screen.findByText("模型列表与当前范围不一致");
  assert.equal(mounted.screen.queryByText("SIMULATED模型服务"), null);
});

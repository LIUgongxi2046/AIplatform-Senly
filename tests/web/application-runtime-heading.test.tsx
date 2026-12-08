import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import type { ServerResponse } from "node:http";
import { JSDOM } from "jsdom";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { fileURLToPath } from "node:url";
import type { SessionView } from "@senly/contracts/core";
import {
  run_id,
  runView,
  snapshot,
  stepView,
  waitView,
} from "./runtime-fixtures";

test("AC-C05 R01与R02正常应用入口读取SIMULATED接口后只显示一份页面标题", async (t) => {
  const id = "00000000-0000-4000-8000-000000000001";
  const session: SessionView = {
    principal: {
      principal_id: id,
      kind: "EMPLOYEE",
      display_name: "SIMULATED页面核验员工",
      status: "ACTIVE",
    },
    memberships: [
      {
        organization_id: id,
        membership_id: id,
        position_id: id,
        role_ids: [],
        valid_from: "2026-01-01T00:00:00Z",
        valid_until: null,
      },
    ],
    capabilities: [
      {
        environment_id: id,
        organization_id: id,
        resource_id: id,
        action: "read",
        purpose: "development",
      },
      {
        environment_id: id,
        organization_id: id,
        resource_id: id,
        action: "notification.read",
        purpose: "development",
      },
    ],
    policy_version: "1",
    current_scope: {
      scope_id: id,
      scope_version: "1",
      organization_id: id,
      environment_id: id,
      membership_id: id,
      position_id: id,
      purpose: "development",
      policy_version: "1",
      selected_at: "2026-11-17T00:00:00Z",
      expires_at: "2099-01-01T00:00:00Z",
    },
  };
  const run = runView({ environment_id: id, organization_id: id });
  const requests: string[] = [];
  let logoutRequests = 0;
  let streamConnections = 0;
  let deliveryConfirmations = 0;
  let streamResponse: ServerResponse | null = null;
  const secondAttempt = "00000000-0000-4000-8000-000000000002";
  const server = createServer(async (request, response) => {
    const url = new URL(request.url ?? "/", "http://localhost");
    requests.push(url.pathname);
    response.setHeader("Content-Type", "application/json");
    response.setHeader("X-Senly-Environment-Mode", "SIMULATED");
    if (url.pathname === "/api/v1/notifications/stream") {
      streamConnections++;
      streamResponse = response;
      response.setHeader("Content-Type", "text/event-stream");
      response.flushHeaders();
      const delivery = {
        schema_version: "1.0.0",
        environment_id: id,
        organization_id: id,
        notification_id: id,
        receiver_id: id,
        attempt_id: id,
        channel: "WORKBENCH",
        displayed_revision: "1",
        source_request_ref: id,
      };
      const event = `id: ${id}\nevent: notification.delivery\ndata: ${JSON.stringify(delivery)}\n\n`;
      response.write(event);
      response.write(event);
      return;
    }
    if (url.pathname === `/api/v1/notifications/${id}/delivery-receipts`) {
      deliveryConfirmations++;
      const chunks = [];
      for await (const chunk of request) chunks.push(Buffer.from(chunk));
      const body = JSON.parse(Buffer.concat(chunks).toString());
      assert.deepEqual(body, {
        attempt_id: body.attempt_id === secondAttempt ? secondAttempt : id,
        displayed_revision: "1",
        source_request_ref: id,
      });
      assert.equal(request.headers["if-match"], undefined);
      assert.ok(request.headers["idempotency-key"]);
      assert.equal(request.headers["x-csrf-token"], "SIMULATED-CSRF");
      if (body.attempt_id === secondAttempt) {
        response.statusCode = 503;
        response.end(
          JSON.stringify({
            code: "DELIVERY_RESULT_UNKNOWN",
            request_id: id,
            message: "SIMULATED确认响应未知",
            recovery_action: "RECONCILE_ORIGINAL",
            retryable: false,
            related_refs: [secondAttempt],
          }),
        );
        return;
      }
      response.statusCode = 201;
      response.end(
        JSON.stringify({
          environment_id: id,
          organization_id: id,
          receipt_id: id,
          kind: "DELIVERY",
          notification_id: id,
          receiver_id: id,
          attempt_id: id,
          channel: "WORKBENCH",
          status: "Delivered",
          started_at: "2026-11-17T00:00:00Z",
          finished_at: "2026-11-17T00:00:01Z",
          source_receipt_ref: id,
          evidence_refs: [id],
          error: null,
        }),
      );
      return;
    }
    if (
      url.pathname ===
      `/api/v1/notifications/${id}/delivery-attempts/${secondAttempt}`
    ) {
      response.end(
        JSON.stringify({
          environment_id: id,
          organization_id: id,
          notification_id: id,
          receiver_id: id,
          attempt_id: secondAttempt,
          channel: "WORKBENCH",
          status: "Delivered",
          started_at: "2026-11-17T00:00:00Z",
          finished_at: "2026-11-17T00:00:01Z",
          source_request_ref: id,
          error: null,
        }),
      );
      return;
    }
    if (url.pathname === "/api/v1/auth/logout") {
      logoutRequests++;
      response.end("{}");
      return;
    }
    if (url.pathname === "/api/v1/session") {
      response.end(JSON.stringify(session));
      return;
    }
    if (url.pathname === `/api/v1/runs/${run_id}`) {
      response.end(JSON.stringify(run));
      return;
    }
    if (url.pathname === `/api/v1/runs/${run_id}/snapshot`) {
      response.end(JSON.stringify(snapshot(run)));
      return;
    }
    if (url.pathname === `/api/v1/runs/${run_id}/steps`) {
      response.end(
        JSON.stringify({
          items: [stepView({ environment_id: id, organization_id: id })],
          as_of: "2026-11-17T00:00:00Z",
        }),
      );
      return;
    }
    if (url.pathname === `/api/v1/runs/${run_id}/waits`) {
      response.end(
        JSON.stringify({
          items: [waitView()],
          next_cursor: null,
          as_of: "2026-11-17T00:00:00Z",
        }),
      );
      return;
    }
    if (url.pathname === "/api/v1/artifacts") {
      assert.equal(url.searchParams.get("source_run_id"), run_id);
      response.end(
        JSON.stringify({
          items: [],
          next_cursor: null,
          as_of: "2026-11-17T00:00:00Z",
        }),
      );
      return;
    }
    assert.ok(["/api/v1/runs", "/api/v1/notifications"].includes(url.pathname));
    response.end(
      JSON.stringify({
        items: [],
        next_cursor: null,
        as_of: "2026-11-17T00:00:00Z",
      }),
    );
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const origin = `http://127.0.0.1:${address.port}`;
  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    url: `${origin}/#R01`,
  });
  Object.assign(globalThis, {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    Element: dom.window.Element,
    Node: dom.window.Node,
    MutationObserver: dom.window.MutationObserver,
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);
  // DOM结构检查读取原型CSV，CSS内容由独立样式检查核验。
  const hooks = registerHooks({
    load(url, context, nextLoad) {
      if (url.endsWith(".csv?raw")) {
        return {
          format: "module",
          shortCircuit: true,
          source: `export default ${JSON.stringify(readFileSync(fileURLToPath(new URL(url)), "utf8"))}`,
        };
      }
      if (url.endsWith(".css")) {
        return { format: "module", shortCircuit: true, source: "export {};" };
      }
      return nextLoad(url, context);
    },
  });
  const { render, screen, cleanup, act, fireEvent, waitFor } = await import(
    "@testing-library/react"
  );
  const { SenlyApplication, ApiClient, queryClient } = await import(
    "../../apps/web/src/mount"
  );
  const { screens } = await import(
    "../../apps/web/src/features/runtime/screens"
  );
  t.after(async () => {
    const queries = queryClient.getQueryCache().getAll();
    cleanup();
    await queryClient.cancelQueries();
    for (const query of queries) query.destroy();
    queryClient.clear();
    globalThis.fetch = originalFetch;
    server.closeAllConnections();
    server.close();
    dom.window.close();
    hooks.deregister();
  });
  const view = render(
    React.createElement(SenlyApplication, {
      api: new ApiClient(() => "SIMULATED-CSRF"),
      modules: screens,
    }),
  );
  await screen.findByText("运行记录为空", {}, { timeout: 10000 });
  await waitFor(() => assert.equal(deliveryConfirmations, 1), {
    timeout: 1500,
  });
  assert.equal(streamConnections, 1);
  const sidebar = screen.getByRole("complementary", { name: "主导航" });
  assert.deepEqual(
    [...sidebar.querySelectorAll("nav a")].map((link) => link.textContent),
    ["业务工作台", "智能体中心", "知识空间", "我的需求", "插件市场", "提案审批"],
  );
  assert.ok(requests.includes("/api/v1/runs"));
  const content = view.container.querySelector("#content");
  assert.ok(content);
  assert.equal(content.querySelectorAll(".page-head").length, 1);
  assert.equal(content.querySelectorAll("h1").length, 1);
  assert.ok(content.querySelector(".toolbar"));
  assert.ok(content.querySelector(".page-head nav.page-breadcrumb"));
  assert.equal(content.querySelectorAll("nav.nav7-secondary").length, 0);
  await act(async () => {
    window.location.hash = `/R02?run=${run_id}`;
  });
  await screen.findByText("SIMULATED人工复核", {}, { timeout: 10000 });
  assert.equal(streamConnections, 1);
  assert.equal(deliveryConfirmations, 1);
  await screen.findByText(
    "当前任务尚未生成可交付成果。",
    {},
    { timeout: 10000 },
  );
  assert.ok(requests.includes(`/api/v1/runs/${run_id}/snapshot`));
  assert.ok(requests.includes(`/api/v1/runs/${run_id}/steps`));
  assert.ok(requests.includes(`/api/v1/runs/${run_id}/waits`));
  assert.equal(content.querySelectorAll(".page-head").length, 1);
  assert.equal(content.querySelectorAll("h1").length, 1);
  assert.equal(content.querySelector("h1")?.textContent, "任务详情");
  assert.deepEqual(
    [...content.querySelectorAll(".page-head nav a")].map(
      (link) => link.textContent,
    ),
    ["业务工作台", "我的任务"],
  );
  assert.ok(screen.getByRole("link", { name: "处理任务" }));
  assert.ok(content.querySelector('.state-strip[aria-label="任务四项状态"]'));
  assert.deepEqual(
    [...content.querySelectorAll(".panel-head h2")].map(
      (element) => element.textContent,
    ),
    ["任务信息", "关联成果", "处理进度", "关联记录"],
  );
  assert.ok(requests.includes("/api/v1/artifacts"));
  const heading = content.querySelector(".page-head");
  assert.ok(heading);
  assert.ok(heading.nextElementSibling?.classList.contains("nav7-secondary"));
  await act(async () => {
    window.location.hash = "L04";
  });
  await screen.findByText("没有找到相关记录", {}, { timeout: 10000 });
  assert.equal(content.querySelectorAll(".page-head").length, 1);
  assert.equal(content.querySelector("h1")?.textContent, "通知中心");
  await act(async () => {
    window.location.hash = `/R02?run=${run_id}`;
  });
  await screen.findByText("SIMULATED人工复核", {}, { timeout: 10000 });
  fireEvent.change(screen.getByRole("combobox", { name: "工作台" }), {
    target: { value: "developer" },
  });
  assert.deepEqual(
    [...sidebar.querySelectorAll("nav a")].map((link) => link.textContent),
    [
      "开发工作台",
      "智能体中心",
      "开发项目",
      "工作流资产",
      "Skills 资产",
      "知识空间",
      "工具与 MCP",
      "接口中心",
      "数据接入",
      "模型服务",
      "测试与评估",
      "运行记录",
      "运行观测",
      "Harness 治理",
      "企业本体治理",
      "插件与 MCP 网关",
    ],
  );
  fireEvent.change(screen.getByRole("combobox", { name: "工作台" }), {
    target: { value: "governance" },
  });
  assert.deepEqual(
    [...sidebar.querySelectorAll("nav a")].map((link) => link.textContent),
    [
      "管理工作台",
      "智能体中心",
      "需求管理",
      "场景建设",
      "员工使用排名",
      "费用与预算",
      "HeySenly 记录",
      "测试与评估",
      "运行记录",
      "运行观测",
      "企业知识审核",
      "模型调用授权",
      "接口访问授权",
      "组织与权限",
      "终端管理",
      "平台设置",
      "Harness 治理",
      "企业本体治理",
      "插件与 MCP 网关",
    ],
  );
  fireEvent.change(screen.getByRole("combobox", { name: "工作台" }), {
    target: { value: "employee" },
  });
  await act(async () => {
    fireEvent.click(
      screen.getByRole("button", { name: "SIMULATED页面核验员工的账户" }),
    );
  });
  assert.equal(window.location.hash, "#/X04");
  assert.equal(logoutRequests, 0);
  await screen.findByLabelText("当前身份");
  assert.ok(screen.getByRole("button", { name: "退出当前会话" }));
  assert.equal(screen.queryByRole("link", { name: "选择组织与岗位" }), null);
  fireEvent.click(screen.getByRole("button", { name: "通知" }));
  await screen.findByText("没有找到相关记录");
  assert.equal(window.location.hash, "#/L04");
  assert.ok(streamResponse);
  const sendEvent = (organization: string) => {
    assert.ok(streamResponse);
    streamResponse.write(
      `id: ${secondAttempt}\nevent: notification.delivery\ndata: ${JSON.stringify(
        {
          schema_version: "1.0.0",
          environment_id: id,
          organization_id: organization,
          notification_id: id,
          receiver_id: id,
          attempt_id: secondAttempt,
          channel: "WORKBENCH",
          displayed_revision: "1",
          source_request_ref: id,
        },
      )}\n\n`,
    );
  };
  await act(async () => sendEvent(secondAttempt));
  await screen.findByText("通知送达事件与当前范围或原发送尝试不一致");
  assert.equal(deliveryConfirmations, 1);
  fireEvent.click(screen.getByRole("button", { name: "重新连接通知" }));
  await waitFor(() => assert.equal(streamConnections, 2));
  assert.equal(deliveryConfirmations, 1);
  await act(async () => sendEvent(id));
  await screen.findByText("SIMULATED确认响应未知");
  assert.equal(deliveryConfirmations, 2);
  fireEvent.click(screen.getByRole("button", { name: "查询原送达结果" }));
  await screen.findByText("原送达结果已经核查，请重新连接通知");
  assert.ok(
    requests.includes(
      `/api/v1/notifications/${id}/delivery-attempts/${secondAttempt}`,
    ),
  );
  assert.equal(deliveryConfirmations, 2);
  fireEvent.click(screen.getByRole("button", { name: "重新连接通知" }));
  await waitFor(() => assert.equal(streamConnections, 3));
  assert.equal(deliveryConfirmations, 2);
  assert.ok(streamResponse);
  await act(async () => streamResponse?.end());
  await screen.findByText("通知连接中断，请查询原送达结果或重新连接");
  await act(async () => new Promise((resolve) => setTimeout(resolve, 3500)));
  assert.equal(streamConnections, 3);
});

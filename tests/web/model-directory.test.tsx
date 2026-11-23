import React from "react";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import test from "node:test";
import { JSDOM } from "jsdom";
import type { ModelView } from "@senly/contracts/capabilities";
import type { SessionView } from "@senly/contracts/core";
import type { IdentityMappingView } from "@senly/contracts/identity";

test("AX-FR07 正常M01入口读取模型目录并使用服务端筛选", async (t) => {
  const id = (value: number) =>
    `00000000-0000-4000-8000-${String(value).padStart(12, "0")}`;
  let session: SessionView = {
    principal: {
      principal_id: id(1),
      kind: "EMPLOYEE",
      display_name: "SIMULATED员工",
      status: "ACTIVE",
    },
    memberships: [
      {
        organization_id: id(2),
        membership_id: id(3),
        position_id: id(4),
        role_ids: [],
        valid_from: "2026-01-01T00:00:00Z",
        valid_until: null,
      },
    ],
    capabilities: [
      {
        environment_id: id(5),
        organization_id: id(2),
        resource_id: id(6),
        action: "model.read",
        purpose: "SIMULATED管理",
      },
    ],
    policy_version: "1",
    current_scope: {
      scope_id: id(7),
      scope_version: "1",
      environment_id: id(5),
      organization_id: id(2),
      membership_id: id(3),
      position_id: id(4),
      purpose: "SIMULATED管理",
      policy_version: "1",
      selected_at: "2026-01-01T00:00:00Z",
      expires_at: "2099-01-01T00:00:00Z",
    },
  };
  const model: ModelView = {
    environment_id: id(5),
    organization_id: id(2),
    model_id: id(6),
    version: "1",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(1),
    updated_at: "2026-01-01T00:00:00Z",
    name: "SIMULATED模型服务",
    owner_id: id(1),
    revision: "1",
    status: "Draft",
    verification_state: "NOT_RUN",
    verification_ref: null,
    verification_revision: null,
    active_configuration: null,
    exit_plan: null,
    last_access_request_ref: null,
    impact_snapshot_ref: null,
    definition: {
      provider: "SIMULATED提供方",
      model_version: "SIMULATED-v1",
      endpoint_ref: id(8),
      region: "SIMULATED区域",
      credential_ref: id(9),
      auth_policy_ref: id(10),
      capabilities: [
        {
          name: "LLM",
          input_schema_ref: id(11),
          output_schema_ref: id(12),
          limits_ref: id(13),
        },
      ],
      input_limits_ref: id(14),
      output_limits_ref: id(15),
      usage_schema_ref: id(16),
      usage_mapping_ref: id(17),
      pricing_version: id(18),
      native_unit: "request",
      data_policy_ref: id(19),
      retention_policy_id: id(20),
      service_objective_ref: id(21),
      timeout_ms: 5000,
    },
  };
  const queries: string[] = [];
  let identityReads = 0;
  let wrongIdentityScope = false;
  const identity: IdentityMappingView = {
    environment_id: id(5),
    organization_id: id(24),
    resource_id: id(30),
    version: "1",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(23),
    updated_at: "2026-01-01T00:00:00Z",
    principal_id: id(31),
    status: "Pending",
    authentication_version: "1",
    policy_version: "1",
    tokens_valid_after: "2026-01-01T00:00:00Z",
    verification_ref: null,
    superseded_by: null,
    definition: {
      identity_provider_id: id(32),
      external_subject: "SIMULATED-employee",
      employee_id: "SIMULATED-EMP",
      display_name: "SIMULATED目录员工",
      employment_state: "Active",
      memberships: [],
      allowed_client_ids: ["SIMULATED-client"],
      source: {
        source_system_id: id(33),
        external_id: "SIMULATED-employee",
        source_version: "1",
        source_record_ref: "urn:senly:simulation:employee",
      },
    },
  };
  const server = createServer((request, response) => {
    const url = new URL(request.url ?? "", "http://localhost");
    response.setHeader("Content-Type", "application/json");
    if (url.pathname === "/api/v1/session")
      response.end(JSON.stringify(session));
    else if (url.pathname === "/api/v1/models") {
      queries.push(url.search);
      const second = url.searchParams.get("cursor") === "SIMULATED-model-next";
      const changedScope = session.principal.principal_id === id(23);
      response.end(
        JSON.stringify({
          items: [
            changedScope
              ? {
                  ...model,
                  organization_id: id(24),
                  model_id: id(25),
                  name: "SIMULATED新范围模型",
                }
              : second
                ? { ...model, model_id: id(22), name: "SIMULATED第二模型" }
                : model,
          ],
          next_cursor: second || changedScope ? null : "SIMULATED-model-next",
          as_of: "2026-01-01T00:00:00Z",
        }),
      );
    } else if (url.pathname === "/api/v1/identity-mappings") {
      identityReads++;
      response.end(
        JSON.stringify({
          items: [identity],
          next_cursor: null,
          as_of: "2026-01-01T00:00:00Z",
        }),
      );
    } else if (url.pathname === `/api/v1/identity-mappings/${id(30)}`) {
      response.end(
        JSON.stringify(
          wrongIdentityScope
            ? { ...identity, organization_id: id(2) }
            : identity,
        ),
      );
    } else if (url.pathname === `/api/v1/models/${id(6)}`) {
      queries.push(url.search);
      response.end(JSON.stringify(model));
    } else {
      response.writeHead(404);
      response.end();
    }
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const origin = `http://127.0.0.1:${address.port}`;
  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    url: `${origin}/#M01`,
    pretendToBeVisual: true,
  });
  Object.assign(globalThis, {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    Element: dom.window.Element,
    MutationObserver: dom.window.MutationObserver,
    requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
    cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);
  const { render, screen, fireEvent, waitFor, cleanup, act } = await import(
    "@testing-library/react"
  );
  const { SenlyApplication, ApiClient, queryClient } = await import(
    "../../apps/web/dist/web.js"
  );
  queryClient.setDefaultOptions({
    queries: { retry: false, gcTime: 0 },
    mutations: { retry: false },
  });
  t.after(() => {
    cleanup();
    queryClient.clear();
    globalThis.fetch = originalFetch;
    dom.window.close();
  });
  render(
    <React.Fragment>
      <SenlyApplication api={new ApiClient(() => "SIMULATED-csrf")} />
    </React.Fragment>,
  );
  await screen.findByText(/SIMULATED模型服务/, {}, { timeout: 15000 });
  assert.ok(
    screen
      .getByRole("link", { name: "查看路由" })
      .getAttribute("href")
      ?.includes(id(6)),
  );
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await screen.findByText(/SIMULATED第二模型/, {}, { timeout: 15000 });
  assert.ok(
    queries.some(
      (query) =>
        new URLSearchParams(query).get("cursor") === "SIMULATED-model-next",
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "上一页" }));
  await screen.findByText(/SIMULATED模型服务/, {}, { timeout: 15000 });
  fireEvent.change(screen.getByLabelText("模型状态筛选"), {
    target: { value: "Draft" },
  });
  await waitFor(() =>
    assert.ok(
      queries.some(
        (query) => new URLSearchParams(query).get("status") === "Draft",
      ),
    ),
  );
  fireEvent.click(
    await screen.findByRole("link", { name: "查看路由" }, { timeout: 15000 }),
  );
  await screen.findByRole(
    "heading",
    { name: "SIMULATED模型服务" },
    { timeout: 15000 },
  );
  await act(async () => {
    window.location.hash = `#/M04?model=${id(6)}&revision=1`;
    window.dispatchEvent(new dom.window.HashChangeEvent("hashchange"));
  });
  await waitFor(() =>
    assert.ok(
      queries.some(
        (query) => new URLSearchParams(query).get("revision") === "1",
      ),
    ),
  );
  await act(async () => {
    window.location.hash = `#/M04?model=${id(6)}&revision=2`;
    window.dispatchEvent(new dom.window.HashChangeEvent("hashchange"));
  });
  await screen.findByText(
    "模型详情与当前范围或配置版本不一致",
    {},
    { timeout: 15000 },
  );
  await act(async () => {
    window.location.hash = "#M01";
    window.dispatchEvent(new dom.window.HashChangeEvent("hashchange"));
  });
  await screen.findByText(/SIMULATED模型服务/, {}, { timeout: 15000 });
  assert.ok(session.memberships[0] && session.capabilities[0]);
  session = {
    ...session,
    principal: {
      ...session.principal,
      principal_id: id(23),
      display_name: "SIMULATED新员工",
    },
    memberships: [{ ...session.memberships[0], organization_id: id(24) }],
    capabilities: [
      {
        ...session.capabilities[0],
        organization_id: id(24),
        resource_id: id(25),
      },
    ],
    current_scope: {
      ...session.current_scope!,
      scope_id: id(26),
      organization_id: id(24),
    },
  };
  await act(async () => {
    await queryClient.invalidateQueries({ queryKey: ["session"] });
  });
  await screen.findByText(/SIMULATED新范围模型/, {}, { timeout: 15000 });
  assert.equal(screen.queryByText(/SIMULATED模型服务/), null);
  await act(async () => {
    window.location.hash = "#G02";
    window.dispatchEvent(new dom.window.HashChangeEvent("hashchange"));
  });
  await screen.findByRole(
    "heading",
    { name: "员工与组织", exact: true },
    { timeout: 15000 },
  );
  const employee = await screen.findByRole(
    "link",
    { name: "SIMULATED目录员工" },
    { timeout: 15000 },
  );
  assert.ok(identityReads > 0);
  fireEvent.click(employee);
  await screen.findByRole(
    "heading",
    { name: "SIMULATED目录员工" },
    { timeout: 15000 },
  );
  assert.ok(screen.getByText("SIMULATED-EMP"));
  wrongIdentityScope = true;
  await act(async () => {
    await queryClient.invalidateQueries({ queryKey: ["scope"] });
  });
  await screen.findByText(
    "员工身份映射与当前范围不一致",
    {},
    { timeout: 15000 },
  );
  assert.equal(screen.queryByText("SIMULATED-EMP"), null);
});

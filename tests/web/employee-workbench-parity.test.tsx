import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";
import type { SessionView } from "@senly/contracts/core";

const GROUP2_FILES = [
  "apps/web/src/features/runtime/WorkbenchPage.tsx",
  "apps/web/src/features/runtime/WorkbenchMetricsPage.tsx",
  "apps/web/src/features/cases/MyTasksPage.tsx",
  "apps/web/src/features/adoption/BusinessEffectPage.tsx",
  "apps/web/src/features/opportunities/RequestsPage.tsx",
  "apps/web/src/features/acceptance/AwaitingAcceptancePage.tsx",
  "apps/web/src/features/chat/ReferencePage.tsx",
  "apps/web/src/features/chat/ChatPage.tsx",
  "apps/web/src/features/assets/ArtifactReviewPage.tsx",
  "apps/web/src/features/identity/SessionScopePage.tsx",
  "apps/web/src/features/identity/SessionPages.tsx",
];

test("Step 4 Group 2: 业务工作台页面源码无无效样式类与内联样式", () => {
  for (const rel of GROUP2_FILES) {
    const source = readFileSync(
      new URL(`../../${rel}`, import.meta.url),
      "utf8",
    );
    assert.equal(
      source.includes("button--primary"),
      false,
      `${rel} 不得包含无效类名 button--primary`,
    );
    if (
      rel.endsWith("WorkbenchPage.tsx") ||
      rel.endsWith("MyTasksPage.tsx") ||
      rel.endsWith("ReferencePage.tsx") ||
      rel.endsWith("ChatPage.tsx")
    ) {
      assert.equal(
        source.includes("style={{"),
        false,
        `${rel} 不得保留内联 style={{}}`,
      );
    }
    if (source.includes("<table")) {
      assert.ok(
        source.includes("table-wrap") || source.includes("RecordTable"),
        `${rel} 的表格必须包裹在 .table-wrap 中`,
      );
    }
  }
});

test("Step 4 Group 2: H01、W01、L02、L06、X01、X04 渲染结构与原型 1:1 一致", async (t) => {
  const id = "00000000-0000-4000-8000-000000000001";
  const session: SessionView = {
    principal: {
      principal_id: id,
      kind: "EMPLOYEE",
      display_name: "李晓晴",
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

  const server = createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://localhost");
    response.setHeader("Content-Type", "application/json");
    if (url.pathname === "/api/v1/session") {
      response.end(JSON.stringify(session));
      return;
    }
    if (url.pathname === "/api/v1/runtime/summary") {
      response.end(
        JSON.stringify({
          total: 12,
          pending_waits: 2,
          states: { Running: 3, Succeeded: 9 },
          recent_runs: [],
          as_of: "2026-11-26T00:00:00Z",
        }),
      );
      return;
    }
    response.end(
      JSON.stringify({
        items: [],
        next_cursor: null,
        total_count: 0,
        as_of: "2026-11-26T00:00:00Z",
      }),
    );
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const origin = `http://127.0.0.1:${address.port}`;

  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    url: `${origin}/`,
    pretendToBeVisual: true,
  });
  Object.assign(globalThis, {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    HTMLDialogElement: dom.window.HTMLDialogElement,
    Element: dom.window.Element,
    Node: dom.window.Node,
    MutationObserver: dom.window.MutationObserver,
    requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
    cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
    getComputedStyle: dom.window.getComputedStyle.bind(dom.window),
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);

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

  const { render, screen, cleanup, waitFor } = await import(
    "@testing-library/react"
  );
  const { MemoryRouter } = await import("react-router");
  const { QueryClientProvider } = await import("@tanstack/react-query");
  const { ApiClient, queryClient } = await import("../../apps/web/src/mount");
  const WorkbenchPage = (
    await import("../../apps/web/src/features/runtime/WorkbenchPage")
  ).default;
  const MyTasksPage = (
    await import("../../apps/web/src/features/cases/MyTasksPage")
  ).default;
  const { SessionScopePage } = await import(
    "../../apps/web/src/features/identity/SessionScopePage"
  );
  const { AccountPage, MissingPage, SystemSettingsPage } = await import(
    "../../apps/web/src/features/identity/SessionPages"
  );

  t.after(async () => {
    cleanup();
    await queryClient.cancelQueries();
    queryClient.clear();
    globalThis.fetch = originalFetch;
    server.closeAllConnections();
    server.close();
    dom.window.close();
    hooks.deregister();
  });

  const api = new ApiClient(() => "SIMULATED-CSRF");
  const baseContext = (screenId: string) => ({
    principal_id: id,
    policy_version: "1",
    environment_id: id,
    organization_id: id,
    screen_id: screenId,
    object_id: "",
    object_version: null,
    session_id: null,
    scope_source: "SESSION" as const,
    scope_id: id,
    scope_version: "1",
    membership_id: id,
    position_id: id,
    purpose: "development",
    request_epoch: 1,
  });

  const renderWithProviders = (node: React.ReactNode) =>
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>{node}</MemoryRouter>
      </QueryClientProvider>,
    );

  // H01
  const h01 = renderWithProviders(
    <WorkbenchPage
      api={api}
      context={baseContext("H01")}
      params={new URLSearchParams()}
      workbench="employee"
    />,
  );
  await waitFor(() =>
    assert.ok(h01.container.querySelector(".metric-grid a.metric.work7-metric")),
  );
  assert.ok(
    h01.container.querySelector(
      '[data-workspace-v7] .home-hero.experience-hero[data-workspace-hero-v9="employee"]',
    ),
  );
  assert.equal(
    h01.container
      .querySelector("img.hero-character")
      ?.getAttribute("src"),
    "/prototype/assets/master/ip-welcome.png",
  );
  assert.equal(
    h01.container.querySelectorAll(".quick-grid.experience-quick a.quick")
      .length,
    4,
  );
  h01.unmount();

  // W01
  const w01 = renderWithProviders(
    <MyTasksPage
      api={api}
      context={baseContext("W01")}
      params={new URLSearchParams()}
      workbench="employee"
    />,
  );
  await waitFor(() =>
    assert.ok(w01.container.querySelector(".work7-table-tools")),
  );
  assert.ok(w01.container.querySelector("[data-workspace-v7] .work7-filter-links"));
  assert.equal(w01.container.querySelectorAll(".button--primary").length, 0);
  w01.unmount();

  // L02
  const l02 = renderWithProviders(
    <SessionScopePage
      api={api}
      session={session}
      selected={() => {}}
      refresh={async () => undefined}
    />,
  );
  assert.ok(
    l02.container.querySelector(
      ".configuration .panel.panel-pad .form-grid .field",
    ),
  );
  assert.ok(
    l02.container.querySelector('.form-actions button.button.primary[type="submit"]'),
  );
  l02.unmount();

  // L06
  const l06 = renderWithProviders(<MissingPage />);
  assert.ok(
    l06.container.querySelector(".system-state .actions a.button.primary"),
  );
  l06.unmount();

  // X01
  const x01 = renderWithProviders(<SystemSettingsPage />);
  assert.equal(
    x01.container.querySelectorAll("nav.settings-grid a.setting-card .icon-tile")
      .length,
    6,
  );
  assert.ok(screen.getByRole("link", { name: "账户与会话" }));
  x01.unmount();

  // X04
  const x04 = renderWithProviders(<AccountPage api={api} />);
  await waitFor(() =>
    assert.ok(x04.container.querySelector("section.configuration .table-wrap table")),
  );
  assert.ok(x04.container.querySelector("section.configuration aside dl.facts"));
  assert.ok(x04.container.querySelector("button.button.danger"));
  x04.unmount();
});

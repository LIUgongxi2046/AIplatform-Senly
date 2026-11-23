import React from "react";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import test from "node:test";
import { JSDOM } from "jsdom";
import { MemoryRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { IdentityMappingView } from "@senly/contracts/identity";
import { ApiClient } from "../../apps/web/src/lib/api";
import { IdentityDirectoryPage } from "../../apps/web/src/features/identity/IdentityDirectoryPage";

test("AX-FR14 员工目录按当前范围查询并使用服务端游标翻页", async (t) => {
  const id = (value: number) =>
    `00000000-0000-4000-8000-${String(value).padStart(12, "0")}`;
  const item = (value: number): IdentityMappingView => ({
    environment_id: id(1),
    organization_id: id(2),
    resource_id: id(value),
    version: "1",
    created_by: id(3),
    created_at: "2026-11-11T00:00:00Z",
    updated_at: "2026-11-11T00:00:00Z",
    principal_id: id(value + 20),
    status: "Pending",
    authentication_version: "1",
    policy_version: "1",
    tokens_valid_after: "2026-11-11T00:00:00Z",
    verification_ref: null,
    superseded_by: null,
    definition: {
      identity_provider_id: id(4),
      external_subject: `SIMULATED-${value}`,
      employee_id: `EMP-${value}`,
      display_name: `SIMULATED员工${value}`,
      employment_state: "Active",
      memberships: [],
      allowed_client_ids: ["SIMULATED-client"],
      source: {
        source_system_id: id(5),
        external_id: `SIMULATED-${value}`,
        source_version: "1",
        source_record_ref: "urn:senly:simulation:identity-directory",
      },
    },
  });
  const queries: string[] = [];
  const server = createServer((request, response) => {
    const url = new URL(request.url ?? "", "http://localhost");
    assert.equal(url.pathname, "/api/v1/identity-mappings");
    queries.push(url.search);
    const second = url.searchParams.get("cursor") === "SIMULATED-next";
    const wrongScope =
      url.searchParams.get("search") === "SIMULATED-wrong-scope";
    response.setHeader("Content-Type", "application/json");
    response.end(
      JSON.stringify({
        items: [
          wrongScope
            ? { ...item(11), organization_id: id(30) }
            : item(second ? 12 : 11),
        ],
        next_cursor:
          second && url.searchParams.get("search") !== "SIMULATED-repeat"
            ? null
            : "SIMULATED-next",
        as_of: "2026-11-11T00:00:00Z",
      }),
    );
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
    url: origin,
  });
  Object.assign(globalThis, {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    Element: dom.window.Element,
    MutationObserver: dom.window.MutationObserver,
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);
  const { render, screen, fireEvent, cleanup, waitFor } = await import(
    "@testing-library/react"
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  t.after(() => {
    cleanup();
    client.clear();
    globalThis.fetch = originalFetch;
    dom.window.close();
  });
  render(
    <React.Fragment>
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <IdentityDirectoryPage
            api={new ApiClient(() => "SIMULATED-csrf")}
            context={{
              principal_id: id(3),
              environment_id: id(1),
              organization_id: id(2),
              policy_version: "1",
              screen_id: "G02",
              object_id: null,
              object_version: null,
              session_id: null,
              request_epoch: 1,
            }}
            params={new URLSearchParams()}
          />
        </MemoryRouter>
      </QueryClientProvider>
    </React.Fragment>,
  );
  await screen.findByText("SIMULATED员工11");
  assert.ok(
    screen
      .getByRole("link", { name: "SIMULATED员工11" })
      .getAttribute("href")
      ?.includes(id(11)),
  );
  fireEvent.change(screen.getByLabelText("跳至页码"), {
    target: { value: "2" },
  });
  await screen.findByText("SIMULATED员工12");
  assert.ok(
    queries.some(
      (query) => new URLSearchParams(query).get("cursor") === "SIMULATED-next",
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "首页" }));
  await screen.findByText("SIMULATED员工11");
  fireEvent.click(screen.getByRole("button", { name: "末页" }));
  await screen.findByText("SIMULATED员工12");
  fireEvent.click(screen.getByRole("button", { name: "首页" }));
  await screen.findByText("SIMULATED员工11");
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await screen.findByText("SIMULATED员工12");
  fireEvent.click(screen.getByRole("button", { name: "上一页" }));
  await screen.findByText("SIMULATED员工11");
  fireEvent.change(screen.getByLabelText("跳至页码"), {
    target: { value: "3" },
  });
  await screen.findByText("目标页码超出当前结果范围");
  assert.ok(screen.getByText("SIMULATED员工11"));
  fireEvent.change(screen.getByLabelText("搜索记录"), {
    target: { value: "EMP-11" },
  });
  await screen.findByText("SIMULATED员工11");
  await waitFor(() => {
    assert.ok(
      queries.some(
        (query) => new URLSearchParams(query).get("search") === "EMP-11",
      ),
    );
  });
  fireEvent.change(screen.getByLabelText("搜索记录"), {
    target: { value: "SIMULATED-repeat" },
  });
  await waitFor(() => {
    assert.ok(
      queries.some(
        (query) =>
          new URLSearchParams(query).get("search") === "SIMULATED-repeat",
      ),
    );
  });
  await screen.findByText("SIMULATED员工11");
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await screen.findByText("SIMULATED员工12");
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await screen.findByText("身份目录游标重复，无法继续翻页");
  assert.ok(screen.getByText("SIMULATED员工12"));
  fireEvent.change(screen.getByLabelText("搜索记录"), {
    target: { value: "SIMULATED-wrong-scope" },
  });
  await screen.findByText("身份目录结果与当前范围不一致");
  assert.equal(screen.queryByText("SIMULATED员工11"), null);
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { JSDOM } from "jsdom";
import { SimulatedRunApi } from "./simulated-run-api.mjs";
import type {
  SessionView,
  SessionScopeSelectionInput,
} from "@senly/contracts/core";

test("AX-FR14 Given SIMULATED多组织与岗位 When 通过L02正常入口选择 Then 保存当前范围并清理原缓存", async (t) => {
  const identifier = (value: number) =>
    `00000000-0000-4000-8000-${String(value).padStart(12, "0")}`;
  const principal = identifier(1);
  const environment = identifier(2);
  const organizations = [identifier(3), identifier(4)];
  const membershipIds = [identifier(5), identifier(6), identifier(7)];
  const positions = [identifier(8), identifier(9), identifier(10)];
  const runService = new SimulatedRunApi(
    principal,
    environment,
    organizations[0],
  );
  runService.run_id = identifier(50);
  let runReads = 0;
  let session: SessionView = {
    principal: {
      principal_id: principal,
      kind: "EMPLOYEE",
      display_name: "SIMULATED多岗位员工",
      status: "ACTIVE",
    },
    memberships: membershipIds.map((membership_id, index) => ({
      organization_id: organizations[index === 2 ? 1 : 0],
      membership_id,
      position_id: positions[index],
      role_ids: [],
      valid_from: "2026-01-01T00:00:00Z",
      valid_until: null,
    })),
    capabilities: organizations.flatMap((organization_id) =>
      ["review", "export"].map((purpose) => ({
        environment_id: environment,
        organization_id,
        resource_id: principal,
        action: "read",
        purpose,
      })),
    ),
    policy_version: "1",
    current_scope: null,
  };
  const writes: {
    input: SessionScopeSelectionInput;
    key: string | undefined;
    csrf: string | undefined;
  }[] = [];
  let reads = 0;
  let conflict = false;
  const server = createServer((request, response) => {
    if (request.url === `/api/v1/runs/${runService.run_id}`) runReads++;
    if (runService.handle(request, response)) return;
    response.setHeader("Content-Type", "application/json");
    response.setHeader("X-Senly-Environment-Mode", "SIMULATED");
    if (request.url === "/api/v1/session" && request.method === "GET") {
      reads++;
      response.end(JSON.stringify(session));
      return;
    }
    assert.equal(request.url, "/api/v1/session/scope");
    assert.equal(request.method, "POST");
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer) => chunks.push(chunk));
    request.on("end", () => {
      const input = JSON.parse(
        Buffer.concat(chunks).toString(),
      ) as SessionScopeSelectionInput;
      writes.push({
        input,
        key: request.headers["idempotency-key"] as string | undefined,
        csrf: request.headers["x-csrf-token"] as string | undefined,
      });
      if (conflict) {
        conflict = false;
        assert.ok(session.current_scope);
        session = {
          ...session,
          current_scope: { ...session.current_scope, scope_version: "3" },
        };
        response.writeHead(409);
        response.end(
          JSON.stringify({
            code: "SCOPE_VERSION_CONFLICT",
            request_id: identifier(40),
            message: "SIMULATED范围版本已经变化",
            recovery_action: "READ_CURRENT",
            retryable: false,
            related_refs: [],
          }),
        );
        return;
      }
      assert.ok(
        session.memberships.some(
          (membership) =>
            membership.organization_id === input.organization_id &&
            membership.membership_id === input.membership_id &&
            membership.position_id === input.position_id,
        ),
      );
      const { expected_scope_version, ...selection } = input;
      assert.equal(
        expected_scope_version,
        session.current_scope?.scope_version ?? null,
      );
      session = {
        ...session,
        current_scope: {
          ...selection,
          scope_id: identifier(20 + writes.length),
          scope_version: String(writes.length),
          selected_at: new Date().toISOString(),
          expires_at: "2099-01-01T00:00:00Z",
        },
      };
      response.end(JSON.stringify(session));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const base = `http://127.0.0.1:${address.port}`;
  const dom = new JSDOM(
    "<!doctype html><html><body><div id='root'></div></body></html>",
    { url: `${base}/#H01`, pretendToBeVisual: true },
  );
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
    originalFetch(new URL(String(input), base), init);
  const { render, screen, waitFor, fireEvent, cleanup } = await import(
    "@testing-library/react"
  );
  const { SenlyApplication, ApiClient, queryClient } = await import(
    "../../apps/web/dist/web.js"
  );
  const { Link } = await import("react-router");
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
  const modules = {
    H01: async () => ({ default: () => <p>SIMULATED范围业务内容</p> }),
    W01: async () => ({
      default: () => (
        <>
          <p>SIMULATED范围业务内容</p>
          <Link to={`/R02?run=${runService.run_id}`}>读取原任务范围</Link>
        </>
      ),
    }),
    R02: async () => ({
      default: ({
        context,
      }: {
        context: { organization_id: string; environment_id: string };
      }) => (
        <p data-testid="original-run-scope">
          {context.organization_id} / {context.environment_id}
        </p>
      ),
    }),
  };
  const view = render(
    <SenlyApplication
      api={new ApiClient(() => "SIMULATED-csrf")}
      modules={modules}
    />,
  );
  const account = () =>
    screen.getByRole("button", { name: "SIMULATED多岗位员工的账户" });
  await waitFor(() => assert.ok(account()), { timeout: 15000 });
  const selectScope = async () => {
    const entry = screen.queryByRole("link", { name: "选择组织与岗位" });
    if (entry) {
      fireEvent.click(entry);
      return;
    }
    window.location.hash = "#/L02";
    window.dispatchEvent(new dom.window.HashChangeEvent("hashchange"));
  };
  assert.equal(screen.queryByText("SIMULATED范围业务内容"), null);
  await selectScope();
  await waitFor(() =>
    assert.ok(screen.getByRole("button", { name: "进入工作空间" })),
  );
  assert.equal(
    (screen.getByLabelText("授权组织") as HTMLSelectElement).value,
    "",
  );
  assert.equal(
    (screen.getByLabelText("当前任职") as HTMLSelectElement).value,
    "",
  );
  assert.equal(writes.length, 0);
  fireEvent.change(screen.getByLabelText("授权组织"), {
    target: { value: organizations[0] },
  });
  fireEvent.change(screen.getByLabelText("当前环境"), {
    target: { value: environment },
  });
  fireEvent.change(screen.getByLabelText("当前任职"), {
    target: { value: membershipIds[1] },
  });
  assert.equal(
    (screen.getByLabelText("当前岗位") as HTMLInputElement).value,
    positions[1],
  );
  fireEvent.change(screen.getByLabelText("访问用途"), {
    target: { value: "review" },
  });
  queryClient.setQueryData(
    ["scope", principal, "SIMULATED-old-cache"],
    "SIMULATED原组织内容",
  );
  fireEvent.click(screen.getByRole("button", { name: "进入工作空间" }));
  fireEvent.click(screen.getByRole("button", { name: "进入工作空间" }));
  await waitFor(
    () =>
      assert.equal(
        screen.queryByText("SIMULATED范围业务内容") !== null,
        true,
        `${window.location.hash} ${view.container.querySelector("main")?.textContent}`,
      ),
    { timeout: 5000 },
  );
  assert.equal(writes.length, 1);
  assert.equal(writes[0].input.membership_id, membershipIds[1]);
  assert.equal(writes[0].input.position_id, positions[1]);
  assert.equal(writes[0].input.purpose, "review");
  assert.ok(writes[0].key);
  assert.equal(writes[0].csrf, "SIMULATED-csrf");
  assert.ok(reads >= 2);
  assert.equal(
    queryClient.getQueryData(["scope", principal, "SIMULATED-old-cache"]),
    undefined,
  );
  await selectScope();
  await waitFor(() =>
    assert.equal(
      (screen.getByLabelText("当前任职") as HTMLSelectElement).value,
      membershipIds[1],
    ),
  );
  fireEvent.change(screen.getByLabelText("当前任职"), {
    target: { value: membershipIds[0] },
  });
  fireEvent.change(screen.getByLabelText("访问用途"), {
    target: { value: "export" },
  });
  fireEvent.click(screen.getByRole("button", { name: "进入工作空间" }));
  await waitFor(() => assert.equal(writes.length, 2));
  await waitFor(
    () =>
      assert.equal(
        screen.queryByText("SIMULATED范围业务内容") !== null,
        true,
        view.container.querySelector("main")?.textContent,
      ),
    { timeout: 5000 },
  );
  assert.equal(writes[1].input.expected_scope_version, "1");
  assert.equal(session.current_scope?.scope_version, "2");
  assert.equal(session.current_scope?.purpose, "export");
  assert.equal(session.current_scope?.position_id, positions[0]);
  await selectScope();
  await waitFor(() => assert.ok(screen.getByLabelText("授权组织")));
  fireEvent.change(screen.getByLabelText("授权组织"), {
    target: { value: organizations[1] },
  });
  assert.equal(
    (screen.getByLabelText("当前任职") as HTMLSelectElement).value,
    "",
  );
  assert.equal(
    (screen.getByLabelText("访问用途") as HTMLSelectElement).value,
    "",
  );
  fireEvent.change(screen.getByLabelText("当前环境"), {
    target: { value: environment },
  });
  fireEvent.change(screen.getByLabelText("当前任职"), {
    target: { value: membershipIds[2] },
  });
  fireEvent.change(screen.getByLabelText("访问用途"), {
    target: { value: "review" },
  });
  conflict = true;
  fireEvent.click(screen.getByRole("button", { name: "进入工作空间" }));
  await waitFor(() => assert.ok(screen.getByText("SIMULATED范围版本已经变化")));
  assert.equal(
    (screen.getByRole("button", { name: "进入工作空间" }) as HTMLButtonElement)
      .disabled,
    true,
  );
  assert.equal(
    (screen.getByLabelText("当前任职") as HTMLSelectElement).value,
    membershipIds[2],
  );
  fireEvent.click(screen.getByRole("button", { name: "重新读取当前身份" }));
  await waitFor(() =>
    assert.equal(
      (
        screen.getByRole("button", {
          name: "进入工作空间",
        }) as HTMLButtonElement
      ).disabled,
      false,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "进入工作空间" }));
  await waitFor(() => assert.ok(screen.getByText("SIMULATED范围业务内容")), {
    timeout: 5000,
  });
  assert.equal(writes.length, 4);
  assert.equal(writes[3].input.expected_scope_version, "3");
  assert.equal(writes[3].input.organization_id, organizations[1]);
  assert.equal(session.current_scope?.scope_version, "4");
  assert.notEqual(writes[3].key, writes[2].key);
  fireEvent.click(screen.getByRole("link", { name: "读取原任务范围" }));
  await waitFor(
    () =>
      assert.equal(
        screen.queryByTestId("original-run-scope")?.textContent,
        `${organizations[0]} / ${environment}`,
      ),
    { timeout: 5000 },
  );
  assert.equal(runReads, 1);
  assert.equal(session.current_scope?.organization_id, organizations[1]);
});

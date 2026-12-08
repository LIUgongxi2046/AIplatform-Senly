import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { JSDOM } from "jsdom";
import { readFile } from "node:fs/promises";
import Papa from "papaparse";
import { sharedValidator } from "../../apps/web/src/lib/schema.ts";
import type { MessageContent } from "@senly/contracts";

test("AC-C05 角色侧栏使用批准入口，路由保留原对象与多值参数", async (t) => {
  const principal = "00000000-0000-4000-8000-000000000001";
  const organization = "00000000-0000-4000-8000-000000000002";
  const environment = "00000000-0000-4000-8000-000000000003";
  const session = {
    principal: {
      principal_id: principal,
      kind: "EMPLOYEE",
      display_name: "SIMULATED员工",
      status: "ACTIVE",
    },
    memberships: [
      {
        organization_id: organization,
        valid_from: "2026-11-11T00:00:00Z",
        valid_until: null,
      },
    ],
    policy_version: "1",
    capabilities: [
      {
        environment_id: environment,
        organization_id: organization,
        resource_id: principal,
        action: "read",
        purpose: "development",
      },
    ],
  };
  let reads = 0;
  let savedText = "SIMULATED服务端正文";
  let writes = 0;
  let readBacks = 0;
  const formValue = () => ({
    version: "2",
    value: {
      schema_version: "1.0.0",
      environment_id: environment,
      organization_id: organization,
      run_id: principal,
      message_id: principal,
      message_version: "2",
      text: savedText,
      next_part_index: 0,
    },
  });
  const server = createServer((request, response) => {
    if (request.url === "/api/v1/simulated-form") {
      response.setHeader("Content-Type", "application/json");
      if (request.method === "POST") {
        writes++;
        const chunks: Buffer[] = [];
        request.on("data", (chunk: Buffer) => chunks.push(chunk));
        request.on("end", () => {
          const body = JSON.parse(Buffer.concat(chunks).toString());
          if (body.version !== "2") {
            response.writeHead(409);
            response.end(
              JSON.stringify({
                code: "VERSION_CONFLICT",
                request_id: principal,
                message: "SIMULATED版本冲突",
                recovery_action: "READ_CURRENT",
                retryable: false,
                related_refs: [],
              }),
            );
          } else {
            savedText = body.value.text;
            response.end("{}");
          }
        });
      } else {
        readBacks++;
        response.end(JSON.stringify(formValue()));
      }
      return;
    }
    assert.equal(request.url, "/api/v1/session");
    reads++;
    response.writeHead(200, {
      "Content-Type": "application/json",
      "X-Senly-Environment": "SIMULATED",
    });
    response.end(JSON.stringify(session));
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
    {
      url: `${base}/#R02?run=original&version=9007199254740993&filter=a&filter=b`,
      pretendToBeVisual: true,
    },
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
  const fetchOriginal = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    fetchOriginal(new URL(String(input), base), init);
  const { render, screen, waitFor, fireEvent, cleanup } = await import(
    "@testing-library/react"
  );
  const { Link } = await import("react-router");
  const {
    SenlyApplication,
    ApiClient,
    Composer,
    VersionedForm,
    MarkdownView,
    queryClient,
  } = await import("../../apps/web/dist/web.js");
  queryClient.setDefaultOptions({
    queries: { retry: false, gcTime: 0 },
    mutations: { retry: false },
  });
  t.after(() => {
    cleanup();
    queryClient.clear();
    dom.window.close();
    globalThis.fetch = fetchOriginal;
  });
  const api = new ApiClient(() => "");
  const modules = {
    R02: async () => ({
      default: ({
        params,
        context,
      }: {
        params: URLSearchParams;
        context: { object_id: string };
      }) => (
        <>
          <Link to="/R02?run=SIMULATED-next&version=2&filter=a&filter=b">
            切换SIMULATED对象
          </Link>
          <p
            data-testid="object"
            data-context-object={context.object_id}
            data-route-object={params.get("run")}
          >
            {context.object_id}|{params.get("version")}|
            {params.getAll("filter").join(",")}
          </p>
        </>
      ),
    }),
  };
  const view = render(<SenlyApplication api={api} modules={modules} />);
  await waitFor(
    () =>
      assert.equal(
        view.container.querySelector('[data-testid="object"]')?.textContent,
        "original|9007199254740993|a,b",
        view.container.querySelector("main")?.textContent,
      ),
    { timeout: 5000 },
  );
  assert.equal(reads, 1);
  const csv = Papa.parse<{ screen_id: string }>(
    await readFile(
      new URL("../../design/prd-prototype-map.csv", import.meta.url),
      "utf8",
    ),
    { header: true, skipEmptyLines: true },
  );
  assert.deepEqual(csv.errors, []);
  const upgradeCsv = Papa.parse<{ screen_id: string }>(
    await readFile(
      new URL("../../design/prd-prototype-map-v1.8.0.csv", import.meta.url),
      "utf8",
    ),
    { header: true, skipEmptyLines: true },
  );
  assert.deepEqual(upgradeCsv.errors, []);
  const registered = new Set([
    ...csv.data.map((page) => page.screen_id),
    ...upgradeCsv.data.map((page) => page.screen_id),
  ]);
  assert.equal(registered.size, 302);
  const roleEntries = [
    ["employee", ["H01", "A01", "K01", "B01", "T15", "N20"]],
    [
      "developer",
      [
        "H01",
        "A01",
        "D01",
        "F01",
        "S01",
        "K01",
        "T01",
        "T11",
        "N01",
        "M01",
        "J01",
        "R01",
        "V01",
        "J09",
        "N17",
        "T15",
      ],
    ],
    [
      "governance",
      [
        "H01",
        "A01",
        "B01",
        "B28",
        "U08",
        "U01",
        "Y22",
        "J01",
        "R01",
        "V01",
        "K20",
        "M12",
        "T14",
        "G01",
        "Z01",
        "X01",
        "J09",
        "N17",
        "T15",
      ],
    ],
  ] as const;
  const sidebar = screen.getByRole("complementary", { name: "主导航" });
  for (const [role, expected] of roleEntries) {
    fireEvent.change(screen.getByLabelText("工作台"), {
      target: { value: role },
    });
    const entries = [
      ...sidebar.querySelectorAll<HTMLAnchorElement>("nav a"),
    ].map((link) => new URL(link.href).hash.replace(/^#\/?/, "").split("?")[0]);
    assert.deepEqual(entries, expected);
    for (const id of entries) assert.ok(registered.has(id));
  }
  fireEvent.change(screen.getByLabelText("工作台"), {
    target: { value: "governance" },
  });
  assert.equal(
    screen.getByTestId("object").textContent,
    "original|9007199254740993|a,b",
  );
  let mismatchedScope = 0;
  const observer = new dom.window.MutationObserver(() => {
    const element = view.container.querySelector<HTMLElement>(
      '[data-testid="object"]',
    );
    if (
      element &&
      element.dataset.contextObject !== element.dataset.routeObject
    )
      mismatchedScope++;
  });
  observer.observe(view.container, {
    subtree: true,
    childList: true,
    attributes: true,
    characterData: true,
  });
  t.after(() => observer.disconnect());
  fireEvent.click(screen.getByText("切换SIMULATED对象"));
  await waitFor(() =>
    assert.equal(
      screen.getByTestId("object").textContent,
      "SIMULATED-next|2|a,b",
    ),
  );
  assert.equal(mismatchedScope, 0);
  observer.disconnect();
  cleanup();
  let sent = 0;
  render(
    <Composer
      submit={async () => {
        sent++;
      }}
      disabled={false}
      maxLength={100}
    />,
  );
  const input = screen.getByLabelText("任务内容");
  fireEvent.change(input, { target: { value: "中文输入" } });
  fireEvent.compositionStart(input);
  fireEvent.keyDown(input, { key: "Enter", isComposing: true });
  assert.equal(sent, 0);
  fireEvent.compositionEnd(input);
  fireEvent.keyDown(input, { key: "Enter", shiftKey: true });
  assert.equal(sent, 0);
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => assert.equal(sent, 1));
  cleanup();
  const initial = formValue();
  initial.version = "1";
  const read = async (signal: AbortSignal) =>
    await (await api.response("/api/v1/simulated-form", signal)).json();
  render(
    <VersionedForm<MessageContent>
      initial={initial as { version: string; value: MessageContent }}
      identity="SIMULATED-form"
      schema={sharedValidator<MessageContent>("MessageContent")}
      save={async (value, version, key, signal) => {
        await api.response("/api/v1/simulated-form", signal, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": key,
          },
          body: JSON.stringify({ value, version }),
        });
      }}
      read={read}
      leave={() => {}}
    >
      {(form) => (
        <label>
          编辑正文
          <input {...form.register("text")} />
        </label>
      )}
    </VersionedForm>,
  );
  fireEvent.change(screen.getByLabelText("编辑正文"), {
    target: { value: "SIMULATED本次编辑" },
  });
  fireEvent.click(screen.getByText("保存内容"));
  await waitFor(() => assert.ok(screen.getByText("保留编辑并采用当前版本")));
  assert.equal(
    (screen.getByLabelText("编辑正文") as HTMLInputElement).value,
    "SIMULATED本次编辑",
  );
  assert.equal(writes, 1);
  fireEvent.click(screen.getByText("保留编辑并采用当前版本"));
  fireEvent.click(screen.getByText("保存内容"));
  fireEvent.click(screen.getByText("保存内容"));
  await waitFor(() => assert.ok(screen.getByText("表单状态 saved")));
  assert.equal(savedText, "SIMULATED本次编辑");
  assert.equal(writes, 2);
  assert.equal(readBacks, 2);
  cleanup();
  const markdown = render(
    <MarkdownView
      text={
        "<script>window.secret=1</script>\n[测试](javascript:alert(1))\n\n**合法正文**"
      }
      verified={false}
    />,
  );
  assert.equal(markdown.container.querySelector("script"), null);
  assert.equal(
    markdown.container.querySelector("a")?.getAttribute("href"),
    null,
  );
  assert.equal(
    markdown.container.querySelector("strong")?.textContent,
    "合法正文",
  );
  cleanup();
  globalThis.fetch = fetchOriginal;
  dom.window.close();
  server.closeAllConnections();
  await new Promise<void>((resolve) => server.close(() => resolve()));
});

import React from "react";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import type { IncomingMessage, ServerResponse } from "node:http";
import type { TestContext } from "node:test";
import { JSDOM } from "jsdom";
import { MemoryRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiClient } from "../../apps/web/src/lib/api";

export type RequestRecord = {
  method: string;
  path: string;
  query: URLSearchParams;
  body: unknown;
};

export type Responder = (
  request: RequestRecord,
) => { status?: number; body: unknown };

async function readBody(request: IncomingMessage) {
  const chunks: Buffer[] = [];
  for await (const chunk of request) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }
  const text = Buffer.concat(chunks).toString("utf8");
  return text ? (JSON.parse(text) as unknown) : null;
}

export async function renderIdentityScreen(
  t: TestContext,
  element: React.ReactElement,
  respond: Responder,
) {
  const requests: RequestRecord[] = [];
  const server = createServer(
    async (request: IncomingMessage, response: ServerResponse) => {
      const url = new URL(request.url ?? "", "http://localhost");
      const record: RequestRecord = {
        method: request.method ?? "GET",
        path: url.pathname,
        query: url.searchParams,
        body: await readBody(request),
      };
      requests.push(record);
      const result = respond(record);
      response.statusCode = result.status ?? 200;
      response.setHeader("Content-Type", "application/json");
      response.end(JSON.stringify(result.body));
    },
  );
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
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
    HTMLFormElement: dom.window.HTMLFormElement,
    Element: dom.window.Element,
    Node: dom.window.Node,
    MutationObserver: dom.window.MutationObserver,
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);
  const { render, screen, fireEvent, waitFor, cleanup, configure } = await import(
    "@testing-library/react"
  );
  configure({ asyncUtilTimeout: 10000 });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  t.after(() => {
    cleanup();
    client.clear();
    globalThis.fetch = originalFetch;
    server.closeAllConnections();
    server.close();
    dom.window.close();
  });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
  return {
    requests,
    screen,
    fireEvent,
    waitFor,
    api: new ApiClient(() => "SIMULATED-csrf"),
  };
}

export function baseContext(screen_id: string) {
  const id = (value: number) =>
    `00000000-0000-4000-8000-${String(value).padStart(12, "0")}`;
  return {
    context: {
      principal_id: id(101),
      environment_id: id(1),
      organization_id: id(2),
      policy_version: "1",
      screen_id,
      object_id: null,
      object_version: null,
      session_id: null,
      scope_id: id(20),
      scope_version: "1",
      membership_id: id(21),
      position_id: id(22),
      purpose: "SIMULATED身份管理",
      scope_source: "SESSION" as const,
      request_epoch: 1,
    },
    workbench: "governance" as const,
    params: new URLSearchParams(),
    api: new ApiClient(() => "SIMULATED-csrf"),
  };
}

export const ids = {
  environment: "00000000-0000-4000-8000-000000000001",
  organization: "00000000-0000-4000-8000-000000000002",
  principal: "00000000-0000-4000-8000-000000000101",
  scope: "00000000-0000-4000-8000-000000000020",
  membership: "00000000-0000-4000-8000-000000000021",
  position: "00000000-0000-4000-8000-000000000022",
};

export function emptyPage(kind: string) {
  return {
    items: [],
    next_cursor: null,
    as_of: "2026-11-17T00:00:00Z",
    kind,
  };
}

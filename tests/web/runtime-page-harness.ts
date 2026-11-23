import React from "react";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import type { TestContext } from "node:test";
import { JSDOM } from "jsdom";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type { ViewContext } from "../../apps/web/src/app/context";

export interface Fixture {
  method?: "GET" | "POST";
  path: string;
  response: unknown | ((url: URL) => unknown);
  status?: number;
}

export interface RecordedRequest {
  method: string;
  path: string;
  url: URL;
  if_match: string | string[] | undefined;
  request_key: string | string[] | undefined;
  body: unknown;
}

class StubEventSource {
  static urls: string[] = [];
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  private listeners = new Map<
    string,
    ((event: MessageEvent<string>) => void)[]
  >();
  constructor(readonly url: string) {
    StubEventSource.urls.push(url);
    setTimeout(() => this.onopen?.(), 0);
  }
  addEventListener(
    name: string,
    listener: (event: MessageEvent<string>) => void,
  ) {
    const values = this.listeners.get(name) ?? [];
    values.push(listener);
    this.listeners.set(name, values);
  }
  close() {
    /* 测试连接不发事件。 */
  }
}

export const viewContext = (
  screen_id: string,
  object_id: string | null = null,
): ViewContext => ({
  principal_id: "00000000-0000-4000-8000-000000000001",
  environment_id: "00000000-0000-4000-8000-000000000005",
  organization_id: "00000000-0000-4000-8000-000000000002",
  policy_version: "1",
  screen_id,
  object_id,
  object_version: null,
  session_id: null,
  request_epoch: 1,
});

export async function setupRuntimePage(t: TestContext, fixtures: Fixture[]) {
  const requests: RecordedRequest[] = [];
  const server = createServer(async (request, response) => {
    const url = new URL(request.url ?? "", "http://localhost");
    const chunks: Buffer[] = [];
    for await (const chunk of request)
      chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
    const input = Buffer.concat(chunks).toString("utf8");
    requests.push({
      method: request.method ?? "GET",
      path: url.pathname,
      url,
      if_match: request.headers["if-match"],
      request_key: request.headers["idempotency-key"],
      body: input ? (JSON.parse(input) as unknown) : null,
    });
    const fixture = fixtures.find(
      (item) =>
        item.path === url.pathname &&
        (item.method ?? "GET") === (request.method ?? "GET"),
    );
    if (!fixture) {
      response.writeHead(404, { "Content-Type": "application/json" });
      response.end(
        JSON.stringify({
          code: "RESOURCE_UNAVAILABLE",
          request_id: "00000000-0000-4000-8000-000000000099",
          message: "SIMULATED测试没有登记当前请求",
          recovery_action: "READ_CURRENT",
          retryable: false,
          related_refs: [],
        }),
      );
      return;
    }
    const body =
      typeof fixture.response === "function"
        ? (fixture.response as (url: URL) => unknown)(url)
        : fixture.response;
    response.writeHead(fixture.status ?? 200, {
      "Content-Type": "application/json",
      "Cache-Control": "no-store",
    });
    response.end(JSON.stringify(body));
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const origin = `http://127.0.0.1:${address.port}`;
  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    url: `${origin}/#R01`,
    pretendToBeVisual: true,
  });
  Object.assign(globalThis, {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    Element: dom.window.Element,
    Node: dom.window.Node,
    Event: dom.window.Event,
    MessageEvent: dom.window.MessageEvent,
    MutationObserver: dom.window.MutationObserver,
    requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
    cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
    IS_REACT_ACT_ENVIRONMENT: true,
    EventSource: StubEventSource,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);
  const rtl = await import("@testing-library/react");
  rtl.configure({ asyncUtilTimeout: 15000 });
  const { ApiClient } = await import("../../apps/web/src/lib/api");
  const api = new ApiClient(() => "SIMULATED-csrf");
  t.after(() => {
    rtl.cleanup();
    globalThis.fetch = originalFetch;
    server.closeAllConnections();
    server.close();
    dom.window.close();
    StubEventSource.urls = [];
  });
  return {
    ...rtl,
    screen: rtl.within(dom.window.document.body),
    origin,
    requests,
    eventSources: StubEventSource.urls,
    api,
    renderPage(
      Component: React.ComponentType<ScreenProps>,
      options: {
        screen_id: string;
        params?: Record<string, string>;
        object_id?: string | null;
      },
    ) {
      return rtl.render(
        React.createElement(Component, {
          context: viewContext(options.screen_id, options.object_id ?? null),
          api,
          params: new URLSearchParams(options.params ?? {}),
          workbench: "employee",
        }),
      );
    },
  };
}

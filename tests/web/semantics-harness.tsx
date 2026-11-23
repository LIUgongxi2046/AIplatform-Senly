import React from "react";
import { JSDOM } from "jsdom";
import { afterEach } from "node:test";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  DirectoryItemView,
  DirectoryPage,
  MetricView,
} from "../../apps/web/src/features/semantics/api";

export interface FetchCall {
  method: string;
  path: string;
  body: unknown;
  headers: Record<string, string>;
}

export const dom = new JSDOM(
  "<!doctype html><html><body><div id='root'></div></body></html>",
  { url: "http://127.0.0.1/", pretendToBeVisual: true },
);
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
  IS_REACT_ACT_ENVIRONMENT: true,
});

afterEach(async () => {
  const { cleanup } = await import("@testing-library/react");
  cleanup();
});

export const PRINCIPAL = "11111111-1111-4111-8111-111111111111";
export const ENVIRONMENT = "22222222-2222-4222-8222-222222222222";
export const ORGANIZATION = "33333333-3333-4333-8333-333333333333";
export const METRIC_ID = "55000000-0000-4000-8000-000000000001";

export function installFetch(
  handler: (call: FetchCall) => { status?: number; body: unknown } | undefined,
): FetchCall[] {
  const calls: FetchCall[] = [];
  globalThis.fetch = async (input, init) => {
    const url = new URL(String(input), "http://127.0.0.1");
    const call: FetchCall = {
      method: init?.method ?? "GET",
      path: url.pathname + url.search,
      body:
        typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
      headers: Object.fromEntries(
        Object.entries((init?.headers ?? {}) as Record<string, string>),
      ),
    };
    calls.push(call);
    const response = handler(call);
    if (!response) throw new Error(`未登记的SIMULATED请求：${call.method} ${call.path}`);
    return new Response(JSON.stringify(response.body), {
      status: response.status ?? 200,
      headers: { "Content-Type": "application/json" },
    });
  };
  return calls;
}

export function context(): ScreenProps["context"] {
  return {
    principal_id: PRINCIPAL,
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    policy_version: "1",
    screen_id: "N07",
    object_id: null,
    object_version: null,
    session_id: null,
    request_epoch: 1,
  };
}

export function props(search = ""): ScreenProps {
  return {
    context: context(),
    api: new ApiClient(() => "SIMULATED-CSRF"),
    params: new URLSearchParams(search),
    workbench: "employee",
  };
}

export async function renderPage(
  element: ReactElement,
  initialEntry = "/N07",
) {
  const { render } = await import("@testing-library/react");
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialEntry]}>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
}

export function errorEnvelope(code: string, message: string) {
  return {
    code,
    request_id: "12121212-1212-4212-8212-121212121212",
    message,
    retryable: false,
    recovery_action: "REAUTHENTICATE",
    related_refs: [],
  };
}

export function metricView(changes: Partial<MetricView> = {}): MetricView {
  return {
    metric_id: METRIC_ID,
    version: "1",
    name: "净销售额",
    identifier: "net_sales",
    formula: "sales_received - completed_refunds",
    dimensions: "组织、门店、商品、日期",
    unit: "元",
    currency: "CNY",
    time_boundary: "营业日 00:00—23:59",
    timezone: "Asia/Shanghai",
    owner_id: PRINCIPAL,
    owner_name: "SIMULATED数据负责人",
    source_ref: "SRC-ERP-SALES",
    source_version: "v1.6",
    calculation_scope: "销售额 − 退款额，按业务日期归属",
    status: "Draft",
    status_label: "草稿",
    created_at: "2026-11-07T10:24:00Z",
    updated_at: "2026-11-07T10:28:00Z",
    ...changes,
  };
}

export function directoryItem(
  changes: Partial<DirectoryItemView> = {},
): DirectoryItemView {
  return {
    ref: METRIC_ID,
    kind: "metric",
    kind_label: "指标",
    name: "净销售额",
    identifier: "net_sales",
    unit: "元",
    constraint_text: "销售额 − 退款额，按业务日期归属",
    source_version: "v1.6",
    owner_name: "SIMULATED数据负责人",
    version: "1",
    status: "Draft",
    status_label: "草稿",
    ...changes,
  };
}

export function directoryPage(
  items: DirectoryItemView[],
  total = items.length,
): DirectoryPage {
  return { items, next_cursor: null, total };
}

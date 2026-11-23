import React from "react";
import { JSDOM } from "jsdom";
import { afterEach } from "node:test";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  MaterialView,
  QueryResult,
  ReviewContext,
  TaskView,
} from "../../apps/web/src/features/pharmacy/api";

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
export const TASK_ID = "56000000-0000-4000-8000-000000000001";
export const MATERIAL_ID = "57000000-0000-4000-8000-000000000001";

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
    screen_id: "P01",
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
  initialEntry = "/P01",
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

export function taskView(changes: Partial<TaskView> = {}): TaskView {
  return {
    task_id: TASK_ID,
    task_number: "DOC-1107-0132",
    subject: "商品说明书版本核查",
    purpose: "资料查询",
    material_id: MATERIAL_ID,
    pharmacist_id: PRINCIPAL,
    pharmacist_name: "SIMULATED药师",
    status: "待复核",
    created_at: "2026-11-07T09:20:00Z",
    updated_at: "2026-11-07T09:20:00Z",
    ...changes,
  };
}

export function materialView(changes: Partial<MaterialView> = {}): MaterialView {
  return {
    material_id: MATERIAL_ID,
    material_name: "商品说明书审核资料",
    material_version: "DOC-v6.1",
    kind: "商品说明书审核资料",
    scope: "内部专业资料核查",
    source: "商品资料库",
    document_ref: "K-DOC-v6.1",
    pharmacist_id: PRINCIPAL,
    pharmacist_name: "SIMULATED药师",
    version_status: "当前有效",
    conflict: "未发现版本冲突",
    updated_at: "2026-11-07T09:20:00Z",
    ...changes,
  };
}

export function queryResult(changes: Partial<QueryResult> = {}): QueryResult {
  return {
    material: materialView(),
    task: taskView(),
    checks: [
      { name: "版本状态", detail: "当前有效", passed: true },
      { name: "资料冲突", detail: "未发现版本冲突", passed: true },
      { name: "访问用途", detail: "资料版本核查", passed: true },
      { name: "复核岗位", detail: "药师", passed: true },
    ],
    ...changes,
  };
}

export function reviewContext(changes: Partial<ReviewContext> = {}): ReviewContext {
  return {
    material: materialView(),
    task: taskView(),
    review: null,
    ...changes,
  };
}

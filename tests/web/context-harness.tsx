import React from "react";
import { JSDOM } from "jsdom";
import { afterEach } from "node:test";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  ContextGrantView,
  ContextTargetPage,
  DataProcessingPolicyView,
  TermsDocumentView,
  VoiceSessionPage,
} from "../../apps/web/src/features/context/api";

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

const dialog = dom.window.HTMLDialogElement.prototype;
if (typeof dialog.showModal !== "function") {
  dialog.showModal = function showModal() {
    this.setAttribute("open", "");
  };
}
if (typeof dialog.close !== "function") {
  dialog.close = function close() {
    this.removeAttribute("open");
  };
}

afterEach(async () => {
  const { cleanup } = await import("@testing-library/react");
  cleanup();
});

export const PRINCIPAL = "11111111-1111-4111-8111-111111111111";
export const ENVIRONMENT = "22222222-2222-4222-8222-222222222222";
export const ORGANIZATION = "33333333-3333-4333-8333-333333333333";
export const DESKTOP_SESSION = "dddddddd-dddd-4ddd-8ddd-dddddddddddd";
export const TARGET = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";

export function installFetch(
  handler: (call: FetchCall) => { status?: number; body: unknown } | undefined,
): FetchCall[] {
  const calls: FetchCall[] = [];
  globalThis.fetch = async (input, init) => {
    const url = new URL(String(input), "http://127.0.0.1");
    const call: FetchCall = {
      method: init?.method ?? "GET",
      path: url.pathname + url.search,
      body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
      headers: Object.fromEntries(
        Object.entries((init?.headers ?? {}) as Record<string, string>),
      ),
    };
    calls.push(call);
    const response = handler(call);
    if (!response)
      throw new Error(`未登记的SIMULATED请求：${call.method} ${call.path}`);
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
    screen_id: "Y03",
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

export async function renderPage(element: ReactElement, initialEntry = "/Y03") {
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

export function contextTargetPage(): ContextTargetPage {
  return {
    items: [
      {
        target_id: TARGET,
        target_name: "ERP 门店补货 · ERP · 门店补货申请",
        target_kind: "window",
        target_kind_label: "当前窗口",
        application: "ERP 门店补货",
      },
      {
        target_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        target_name: "WPS 表格 · 11月门店经营汇总.xlsx",
        target_kind: "file",
        target_kind_label: "文件",
        application: "WPS 表格",
      },
    ],
    next_cursor: null,
    total: 2,
    as_of: "2026-11-17T02:00:00Z",
  };
}

export function dataProcessingPolicyView(): DataProcessingPolicyView {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    policy_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    version: "1",
    updated_at: "2026-11-17T02:00:00Z",
    processing_region: "华南一区",
    provider: "企业统一模型网关",
    task_retention: "180 天",
    audit_retention: "365 天",
    personal_memory: "仅本人主动保存",
    export_permission: "授权岗位",
    effective_version: "POLICY-v1.8",
    frozen_retention: "进行中的质量处置与财务争议保留至结案后 365 天",
    export_record: "下载申请、原始范围和接收岗位分别留档",
    region_policy_version: "DATA-REGION-CN-SOUTH-v2.1",
  };
}

export function termsDocumentView(): TermsDocumentView {
  return {
    terms_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    title: "服务条款与隐私说明",
    body: "正式服务条款与隐私文本待企业提供。",
    version_label: "待发布",
    effective_date: "待发布",
    updated_at: "2026-11-17T02:00:00Z",
  };
}

export function voiceSessionPage(
  total = 0,
): VoiceSessionPage {
  const items =
    total > 0
      ? [
          {
            voice_session_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
            transcript: "体育西店补货维生素C片五十六盒",
            target_name: "ERP 门店补货",
            key_fields: { 商品: "维生素C片", 门店: "体育西店" },
            created_at: "2026-11-17T02:00:00Z",
          },
        ]
      : [];
  return {
    items,
    next_cursor: null,
    total,
    as_of: "2026-11-17T02:00:00Z",
  };
}

export function deviceSession() {
  return { desktop_session_id: DESKTOP_SESSION };
}

export function contextGrantView(): ContextGrantView {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    context_grant_id: "ffffffff-ffff-4fff-8fff-ffffffffffff",
    version: "1",
    created_at: "2026-11-17T02:00:00Z",
    created_by: PRINCIPAL,
    updated_at: "2026-11-17T02:00:00Z",
    device_session_id: DESKTOP_SESSION,
    principal_id: PRINCIPAL,
    types: ["window"],
    targets: [TARGET],
    purpose: "核对补货参数并保存申请草稿",
    expires_at: "2026-11-17T03:00:00Z",
    scope_ref: ORGANIZATION,
    processing_region: "华南一区",
    retention_policy_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
    state: "Active",
    state_label: "采集中",
    revocation_ref: null,
    capture_stopped_receipt_ref: null,
    revoke_reason: null,
  };
}

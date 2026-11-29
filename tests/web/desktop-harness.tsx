import React from "react";
import { JSDOM } from "jsdom";
import { afterEach } from "node:test";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  AssistantSettingsView,
  ClientReleasePage,
  DesktopSessionView,
} from "../../apps/web/src/features/desktop/api";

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
    screen_id: "Y01",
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

export async function renderPage(element: ReactElement, initialEntry = "/Y01") {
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

export function session() {
  return {
    principal: {
      principal_id: PRINCIPAL,
      kind: "EMPLOYEE",
      display_name: "李晓晴",
      status: "Active",
    },
    memberships: [],
    capabilities: [],
    policy_version: "1",
  };
}

export function desktopSessionView(
  changes: Partial<DesktopSessionView> = {},
): DesktopSessionView {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    desktop_session_id: DESKTOP_SESSION,
    version: "1",
    created_at: "2026-11-17T02:00:00Z",
    created_by: PRINCIPAL,
    updated_at: "2026-11-17T02:00:00Z",
    device_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    principal_id: PRINCIPAL,
    os_session_id: "WINDOWS-SESSION-001",
    target_account_ref: null,
    scope_ref: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    state: "Authenticated",
    state_label: "已认证",
    started_at: "2026-11-17T02:00:00Z",
    ended_at: null,
    run_ids: [],
    review_ref: null,
    retention_policy_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
    target_application_ref: null,
    outcome: null,
    review_state: null,
    draft_state: null,
    question_ref: null,
    guidance_timeline_ref: null,
    draft_snapshot_ref: null,
    revoke_reason: null,
    ...changes,
  };
}

export function assistantSettingsView(
  changes: Partial<AssistantSettingsView> = {},
): AssistantSettingsView {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    principal_id: PRINCIPAL,
    version: "1",
    updated_at: "2026-11-17T02:00:00Z",
    shortcut_key: "CommandOrControl+Shift+Space",
    tray_entry: true,
    floating_entry: true,
    voice_input: true,
    voice_output: true,
    default_authorization: true,
    quiet_period: "22:00—08:00",
    lock_screen_hide: true,
    auto_read: false,
    continuous_listening: false,
    reading_speed: "自然",
    ...changes,
  };
}

export function clientReleasePage(): ClientReleasePage {
  return {
    items: [
      {
        environment_id: ENVIRONMENT,
        organization_id: ORGANIZATION,
        release_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        platform: "Windows",
        client_version: null,
        architecture: null,
        state: "Pending",
        state_label: "待发布",
        signer: null,
        checksum: null,
        install_doc_ref: null,
        version: "1",
        updated_at: "2026-11-17T02:00:00Z",
      },
      {
        environment_id: ENVIRONMENT,
        organization_id: ORGANIZATION,
        release_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        platform: "macOS",
        client_version: null,
        architecture: null,
        state: "Pending",
        state_label: "待发布",
        signer: null,
        checksum: null,
        install_doc_ref: null,
        version: "1",
        updated_at: "2026-11-17T02:00:00Z",
      },
    ],
    next_cursor: null,
    total: 2,
    as_of: "2026-11-17T02:00:00Z",
  };
}

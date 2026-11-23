import React from "react";
import { JSDOM } from "jsdom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  AdoptionTaskRecord,
  AdoptionView,
  ExpansionReviewView,
  ValueRecordView,
} from "../../apps/web/src/features/adoption/api";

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
  HTMLFormElement: dom.window.HTMLFormElement,
  HTMLDialogElement: dom.window.HTMLDialogElement,
  FormData: dom.window.FormData,
  Element: dom.window.Element,
  Node: dom.window.Node,
  MutationObserver: dom.window.MutationObserver,
  requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
  cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
  getComputedStyle: dom.window.getComputedStyle.bind(dom.window),
  IS_REACT_ACT_ENVIRONMENT: true,
});

const rect = {
  x: 0,
  y: 0,
  width: 10,
  height: 10,
  top: 0,
  left: 0,
  right: 10,
  bottom: 10,
  toJSON: () => ({}),
};
dom.window.HTMLElement.prototype.getClientRects = function getClientRects() {
  return [rect] as unknown as DOMRectList;
};
dom.window.HTMLElement.prototype.getBoundingClientRect =
  function getBoundingClientRect() {
    return rect as unknown as DOMRect;
  };
Object.defineProperty(dom.window.HTMLElement.prototype, "offsetParent", {
  configurable: true,
  get() {
    return this.parentElement;
  },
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
    principal_id: "11111111-1111-4111-8111-111111111111",
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    policy_version: "1",
    screen_id: "B15",
    object_id: null,
    object_version: null,
    session_id: null,
    request_epoch: 1,
  };
}

export function props(
  search = "",
  workbench: ScreenProps["workbench"] = "governance",
): ScreenProps {
  return {
    context: context(),
    api: new ApiClient(() => "SIMULATED-CSRF"),
    params: new URLSearchParams(search),
    workbench,
  };
}

export async function renderPage(
  element: ReactElement,
  initialEntry = "/B15",
) {
  const { render, cleanup } = await import("@testing-library/react");
  cleanup();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const result = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialEntry]}>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...result, cleanup };
}

export function adoptionView(changes: Partial<AdoptionView> = {}): AdoptionView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    resource_id: "55555555-5555-4555-8555-555555555555",
    version: "1",
    created_by: "22222222-2222-4222-8222-222222222222",
    created_at: "2026-11-07T02:00:00Z",
    definition: {
      name: "广东运营中心经营日报采用队列",
      scope_ref: "66666666-6666-4666-8666-666666666666",
      use_case_id: null,
      start_at: "2026-11-01T00:00:00Z",
      end_at: "2026-11-07T23:59:59Z",
      task_set_snapshot_ref: "77777777-7777-4777-8777-777777777777",
      eligibility_rule_version: "88888888-8888-4888-8888-888888888888",
      baseline_ref: null,
      comparison_ref: null,
      measurement_policy_ref: "99999999-9999-4999-8999-999999999999",
    },
    summary: {
      task_set_snapshot_ref: "77777777-7777-4777-8777-777777777777",
      all_tasks: "1480",
      eligible: "1480",
      entered_ai: "1186",
      adopted_original: "1024",
      adopted_modified: "0",
      adopted_completed: "983",
      completed: "1186",
      quality_accepted: "983",
      unused: "0",
      abandoned: "0",
      refused: "0",
      assisted: "0",
      cancelled: null,
      failed: null,
      waiting: null,
      timed_out: null,
      unknown: null,
      metric_result_ref: null,
    },
    verification_ref: null,
    business_confirmation_ref: null,
    ...changes,
  };
}

export function taskRecord(changes: Partial<AdoptionTaskRecord> = {}): AdoptionTaskRecord {
  return {
    record_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    task_cohort_id: "55555555-5555-4555-8555-555555555555",
    recorded_by: "22222222-2222-4222-8222-222222222222",
    recorded_at: "2026-11-07T02:00:00Z",
    observation: {
      business_key: "BIZ-202611-0001",
      source_task_ref: "RUN-1107-0842",
      run_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
      eligible: true,
      entered_ai: true,
      adoption: "ORIGINAL",
      business_complete: true,
      quality_accepted: true,
      reason: "员工确认使用当前结果",
      evidence_refs: ["EVI-ADOPT-0001"],
      occurred_at: "2026-11-07T10:24:00Z",
    },
    ...changes,
  };
}

export function valueRecordView(
  changes: Partial<ValueRecordView> = {},
): ValueRecordView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    resource_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    version: "1",
    created_by: "22222222-2222-4222-8222-222222222222",
    created_at: "2026-11-07T02:00:00Z",
    definition: {
      task_cohort_id: "55555555-5555-4555-8555-555555555555",
      scope_ref: "66666666-6666-4666-8666-666666666666",
      start_at: "2026-11-01T00:00:00Z",
      end_at: "2026-11-07T23:59:59Z",
      baseline_ref: "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
      comparison_ref: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
      full_time_ref: "ffffffff-ffff-4fff-8fff-ffffffffffff",
      cost_ref: "10101010-1010-4010-8010-101010101010",
      attribution_limits: "仅覆盖广东 128 家门店",
      measurement_kind: "ACTUAL",
    },
    calculation_state: "CONFIRMED",
    calculation_result_ref: "20202020-2020-4020-8020-202020202020",
    verification_ref: "30303030-3030-4030-8030-303030303030",
    finance_decision_ref: "40404040-4040-4040-8040-404040404040",
    confirmed_by: "22222222-2222-4222-8222-222222222222",
    confirmed_at: "2026-11-07T03:00:00Z",
    ...changes,
  };
}

export function expansionView(
  changes: Partial<ExpansionReviewView> = {},
): ExpansionReviewView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    expansion_review_id: "50505050-5050-4050-8050-505050505050",
    version: "1",
    created_by: "22222222-2222-4222-8222-222222222222",
    created_at: "2026-11-07T02:00:00Z",
    scene_id: null,
    new_scope: "广西运营中心",
    differences: "区域指标映射与门店层级差异",
    tests_and_receivers: "新增 32 家门店测试，接收岗位为广西运营主管",
    budget: "2000.00",
    evidence_refs: ["EVI-EXPAND-0001"],
    reason: "复用广东经营日报能力",
    decision: "APPROVE_AFTER_VERIFICATION",
    decision_label: "验证后批准",
    confirmed: true,
    ...changes,
  };
}

export function page<T>(items: T[], total = items.length) {
  return {
    items,
    next_cursor: null,
    total,
    as_of: "2026-11-07T03:00:00Z",
  };
}

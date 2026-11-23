import React from "react";
import { JSDOM } from "jsdom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  EvidenceView,
  ExitView,
  HistoryEntry,
  ReviewView,
  RoadmapView,
  SceneView,
  ScoreView,
  ServiceRequestView,
} from "../../apps/web/src/features/opportunities/api";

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
    const path = new URL(String(input), "http://127.0.0.1").pathname
      + new URL(String(input), "http://127.0.0.1").search;
    const call: FetchCall = {
      method: init?.method ?? "GET",
      path,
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
    screen_id: "B01",
    object_id: null,
    object_version: null,
    session_id: null,
    request_epoch: 1,
  };
}

export function props(
  search = "",
  workbench: ScreenProps["workbench"] = "employee",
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
  initialEntry = "/B01",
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

export function requestView(
  changes: Partial<ServiceRequestView> = {},
): ServiceRequestView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    request_id: "44444444-4444-4444-8444-444444444444",
    request_number: "REQ-202611-0001",
    version: "1",
    created_at: "2026-11-07T02:00:00Z",
    created_by: "11111111-1111-4111-8111-111111111111",
    updated_at: "2026-11-07T03:00:00Z",
    title: "日报跨日退款核对",
    system: "BI 经营看板",
    scope: "广州 24 家门店",
    goal: "核对营业日与退款入账日。",
    acceptance: "跨日退款 18 条。",
    due_date: "2026-11-10",
    department: "运营管理中心",
    owner_id: "11111111-1111-4111-8111-111111111111",
    owner_name: "SIMULATED员工",
    assignee_id: "22222222-2222-4222-8222-222222222222",
    assignee_name: "SIMULATED管理",
    status: "AwaitingAcceptance",
    status_label: "待我验收",
    attachments: ["业务流程与异常清单-v1.1.xlsx"],
    criteria: [
      { label: "正常与异常样例符合业务口径", checked: true },
      { label: "输出可追溯到对应资料和版本", checked: false },
      { label: "权限、未知回执与人工处理符合约定", checked: false },
      { label: "接收岗位与使用说明已确认", checked: false },
    ],
    timeline: [
      {
        at: "2026-11-07T03:00:00Z",
        actor_id: "11111111-1111-4111-8111-111111111111",
        actor_name: "SIMULATED员工",
        title: "提交需求",
        note: "提交业务目标",
        status: "AwaitingAcceptance",
      },
    ],
    versions: [],
    can_supplement: false,
    can_accept: true,
    can_cancel: true,
    ...changes,
  };
}

export function sceneView(changes: Partial<SceneView> = {}): SceneView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    scene_id: "55555555-5555-4555-8555-555555555555",
    version: "2",
    created_at: "2026-11-06T02:00:00Z",
    created_by: "22222222-2222-4222-8222-222222222222",
    updated_at: "2026-11-07T03:00:00Z",
    title: "门店经营日报",
    domain: "经营分析",
    owner_id: "22222222-2222-4222-8222-222222222222",
    owner_name: "SIMULATED管理",
    system: "BI 经营看板",
    scope: "广东 128 家门店",
    objective: "日报数据与结算记录一致。",
    status: "Operating",
    status_label: "运营中",
    readiness_ref: "66666666-6666-4666-8666-666666666666",
    readiness_revision: "4",
    readiness_state: "APPROVED",
    readiness_label: "已准入",
    readiness_missing: [],
    value_record_ref: "77777777-7777-4777-8777-777777777777",
    latest_score: "92.00",
    evidence_refs: ["EVI-REPORT-v1.2"],
    dependencies: ["销售指标 v1.6"],
    criteria: [
      {
        condition: "日报数据与结算一致",
        registered: "118 / 120 通过",
        pending: "2 项跨日退款待复核",
      },
    ],
    budget: "4000.00",
    published_version: "v2.4.1",
    can_manage: true,
    ...changes,
  };
}

export function evidenceView(
  changes: Partial<EvidenceView> = {},
): EvidenceView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    evidence_id: "88888888-8888-4888-8888-888888888888",
    version: "1",
    created_at: "2026-11-05T02:00:00Z",
    created_by: "22222222-2222-4222-8222-222222222222",
    scene_id: "55555555-5555-4555-8555-555555555555",
    title: "门店操作访谈",
    source: "佛山 · 门店操作访谈",
    published_on: "2026-11-01",
    checked_on: "2026-11-05",
    version_label: "v1.2",
    industry_fact: "人工汇总重复。",
    limits: "仅覆盖 12 家门店。",
    business_step: "经营日报汇总",
    locator: "访谈记录第 3 页",
    state: "Verified",
    state_label: "已核查",
    note: "访谈对象为运营主管。",
    ...changes,
  };
}

export function scoreView(changes: Partial<ScoreView> = {}): ScoreView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    score_id: "99999999-9999-4999-8999-999999999999",
    scene_id: "55555555-5555-4555-8555-555555555555",
    revision: "1",
    created_at: "2026-11-07T02:00:00Z",
    created_by: "22222222-2222-4222-8222-222222222222",
    value_points: 28,
    data_points: 24,
    frequency_points: 20,
    delivery_points: 20,
    weighted_score: "92.00",
    score_state: "Known",
    readiness_ref: "66666666-6666-4666-8666-666666666666",
    value_record_ref: "77777777-7777-4777-8777-777777777777",
    evidence_refs: ["EVI-REPORT-v1.2"],
    reason: "业务任务与资料完整。",
    reviewer_id: "22222222-2222-4222-8222-222222222222",
    ...changes,
  };
}

export function roadmapView(changes: Partial<RoadmapView> = {}): RoadmapView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    roadmap_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    scene_id: "55555555-5555-4555-8555-555555555555",
    revision: "1",
    created_at: "2026-11-07T02:00:00Z",
    created_by: "22222222-2222-4222-8222-222222222222",
    near_term_goal: "完成广东 128 家门店经营日报应用",
    long_term_goal: "扩展至其他运营区域",
    priority: "P0",
    dependencies: ["销售指标 v1.6"],
    resources: ["运营 2 人"],
    acceptance_conditions: "日报核对时间减少 30%。",
    receiver_id: "22222222-2222-4222-8222-222222222222",
    receiver_name: "SIMULATED管理",
    decision_version: "ROADMAP-v1.3",
    evidence_refs: ["EVI-REPORT-v1.2"],
    reason: "业务任务与资料完整。",
    ...changes,
  };
}

export function reviewView(changes: Partial<ReviewView> = {}): ReviewView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    review_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    scene_id: "55555555-5555-4555-8555-555555555555",
    created_at: "2026-11-07T02:00:00Z",
    created_by: "22222222-2222-4222-8222-222222222222",
    decision: "CONTINUE",
    decision_label: "继续",
    scope: "广东 128 家门店",
    readiness_ref: "66666666-6666-4666-8666-666666666666",
    readiness_revision: "4",
    value_record_ref: "77777777-7777-4777-8777-777777777777",
    evidence_refs: ["EVI-REPORT-v1.2"],
    reason: "当前准入有效。",
    ...changes,
  };
}

export function exitView(changes: Partial<ExitView> = {}): ExitView {
  return {
    environment_id: "22222222-2222-4222-8222-222222222222",
    organization_id: "33333333-3333-4333-8333-333333333333",
    exit_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    scene_id: "55555555-5555-4555-8555-555555555555",
    version: "1",
    created_at: "2026-11-07T02:00:00Z",
    created_by: "22222222-2222-4222-8222-222222222222",
    status: "PendingHandoff",
    status_label: "等待退出交接",
    scope: "广东 128 家门店",
    open_items: "2 项异常处置待接收",
    receiver_id: "22222222-2222-4222-8222-222222222222",
    receiver_name: "SIMULATED管理",
    effective_at: "2026-11-30T00:00:00Z",
    readiness_ref: "66666666-6666-4666-8666-666666666666",
    value_record_ref: "77777777-7777-4777-8777-777777777777",
    evidence_refs: ["EVI-REPORT-v1.2"],
    reason: "业务流程调整。",
    handoff_refs: ["HANDOFF-FR30-001"],
    stop_result_ref: null,
    open_items_receipt_ref: null,
    ...changes,
  };
}

export function historyEntry(
  changes: Partial<HistoryEntry> = {},
): HistoryEntry {
  return {
    kind: "review",
    object_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    at: "2026-11-07T02:00:00Z",
    actor_id: "22222222-2222-4222-8222-222222222222",
    actor_name: "SIMULATED管理",
    title: "CONTINUE",
    detail: "当前准入有效。",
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

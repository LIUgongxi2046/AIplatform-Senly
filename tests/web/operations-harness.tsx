import React from "react";
import { JSDOM } from "jsdom";
import { afterEach } from "node:test";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  AnalysisIssue,
  Approval,
  InventoryException,
  InventoryExceptionPage,
  InventorySummary,
  MetricDetail,
  MetricReport,
  Recommendation,
  Timeliness,
} from "../../apps/web/src/features/operations/api";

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
  FormData: dom.window.FormData,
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
export const MANAGER = "22222222-2222-4222-8222-222222222222";
export const CASE_ID = "48000000-0000-4000-8000-000000000248";
export const RECOMMENDATION_ID = "58000000-0000-4000-8000-000000000248";
export const APPROVAL_ID = "68000000-0000-4000-8000-000000000248";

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
    screen_id: "E01",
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
  initialEntry = "/E01",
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

export function session() {
  return {
    principal: {
      principal_id: PRINCIPAL,
      kind: "EMPLOYEE",
      display_name: "SIMULATED员工",
      status: "Active",
    },
    memberships: [],
    capabilities: [],
    policy_version: "1",
  };
}

export function reportView(changes: Partial<MetricReport> = {}): MetricReport {
  return {
    query_id: "78000000-0000-4000-8000-000000000001",
    scope_label: "广东运营中心",
    store_ids: [],
    from_date: "2026-11-01",
    to_date: "2026-11-07",
    data_as_of: "2026-11-07T10:25:00Z",
    source_version: "erp-sales-20261107-1025",
    metric_version: "v1.6",
    mapping_version: "map-2026.11",
    quality_state: "Verified",
    quality_label: "已核查",
    missing_reason: null,
    conclusion_allowed: true,
    stores: [
      { store_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", store_name: "广州天河体育西店" },
      { store_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", store_name: "广州越秀中山店" },
    ],
    metrics: [
      {
        code: "net_sales",
        label: "净销售额",
        unit: "元",
        precision: 2,
        formula: "销售实收金额 − 已完成退款金额",
        source: "ERP 销售结算",
        value: "281740",
        numerator: "281740",
        denominator: null,
        delta: "+8.6%",
        quality_state: "Verified",
      },
      {
        code: "orders",
        label: "成交订单",
        unit: "笔",
        precision: 0,
        formula: "已完成支付且未全额退款的订单数",
        source: "ERP 销售结算",
        value: "3811",
        numerator: "3811",
        denominator: null,
        delta: "+6.2%",
        quality_state: "Verified",
      },
      {
        code: "average_order_value",
        label: "客单价",
        unit: "元",
        precision: 2,
        formula: "净销售额 ÷ 成交订单数",
        source: "ERP 销售结算",
        value: "73.93",
        numerator: "281740",
        denominator: "3811",
        delta: "+2.3%",
        quality_state: "Verified",
      },
      {
        code: "gross_margin",
        label: "毛利率",
        unit: "%",
        precision: 1,
        formula: "(净销售额 − 销售成本) ÷ 净销售额",
        source: "ERP 销售结算",
        value: "28.6",
        numerator: null,
        denominator: null,
        delta: "+0.8%",
        quality_state: "Verified",
      },
    ],
    ranking: [
      {
        store_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        store_name: "广州天河体育西店",
        value: "86420",
        order_value: "1100",
        delta: "+12.4%",
        status: "正常",
      },
      {
        store_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        store_name: "广州越秀中山店",
        value: "74680",
        order_value: "1032",
        delta: "+8.2%",
        status: "正常",
      },
    ],
    trend: [
      { label: "11-01", value: "21642" },
      { label: "11-07", value: "28462" },
    ],
    can_create_issue: true,
    ...changes,
  };
}

export function detailView(changes: Partial<MetricDetail> = {}): MetricDetail {
  return {
    query_id: "78000000-0000-4000-8000-000000000001",
    metric_code: "net_sales",
    name: "净销售额",
    unit: "元",
    precision: 2,
    formula: "销售实收金额 − 已完成退款金额",
    dimensions: ["组织", "门店", "日期"],
    metric_version: "v1.6",
    mapping_version: "map-2026.11",
    source: "ERP 销售结算",
    data_as_of: "2026-11-07T10:25:00Z",
    quality_state: "Verified",
    quality_label: "已核查",
    missing_reason: null,
    conclusion_allowed: true,
    values: reportView().ranking,
    trend: reportView().trend,
    ...changes,
  };
}

export function issueView(changes: Partial<AnalysisIssue> = {}): AnalysisIssue {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    issue_id: "88000000-0000-4000-8000-000000000001",
    issue_number: "ISSUE-20261117-ABC123",
    version: "1",
    created_at: "2026-11-17T02:00:00Z",
    created_by: PRINCIPAL,
    updated_at: "2026-11-17T02:00:00Z",
    query_id: reportView().query_id,
    name: "天河区域销售波动核查",
    evidence_ref: "REPORT-1107-0842",
    hypothesis: "客流下降与活动周期影响",
    owner_id: PRINCIPAL,
    owner_name: "SIMULATED员工",
    due_date: "2026-12-08",
    metric_code: "net_sales",
    metric_version: "v1.6",
    priority: "高",
    scope: "广东运营中心 / 2026-11-01 至 2026-11-07",
    verification_materials: ["销售结算", "退款完成时点"],
    status: "PendingVerification",
    status_label: "待验证",
    can_assign: true,
    ...changes,
  };
}

export function inventoryView(
  changes: Partial<InventoryException> = {},
): InventoryException {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    case_id: CASE_ID,
    case_number: "INV-0248",
    version: "1",
    sku: "SKU-100248",
    product_name: "维生素C片",
    store_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    store_name: "广州天河体育西店",
    exception_type: "库存不足",
    current_stock: "24",
    safety_stock: "80",
    unit: "盒",
    batch: "LOT-261005",
    daily_sales: "12",
    unit_price: "12",
    data_as_of: "2026-11-07T10:24:00Z",
    source: "WMS / ERP",
    source_version: "wms-20261107-1024",
    rule_version: "RULE-INV-1.0",
    status: "Pending",
    status_label: "待处理",
    owner_id: MANAGER,
    owner_name: "SIMULATED管理",
    next_step: "计算处置建议",
    latest_recommendation_id: null,
    can_recommend: true,
    ...changes,
  };
}

export function inventoryPage(
  items: InventoryException[],
  total = items.length,
): InventoryExceptionPage {
  return {
    items,
    next_cursor: null,
    total,
    as_of: "2026-11-07T10:25:00Z",
  };
}

export function summaryView(changes: Partial<InventorySummary> = {}): InventorySummary {
  return {
    counts: { 待处理: 24, 待审批: 8 },
    total: 24,
    low_stock: 12,
    pending_recommendations: 8,
    in_fulfillment: 16,
    as_of: "2026-11-07T10:25:00Z",
    ...changes,
  };
}

export function recommendationView(
  changes: Partial<Recommendation> = {},
): Recommendation {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    recommendation_id: RECOMMENDATION_ID,
    case_id: CASE_ID,
    version: "1",
    revision: "1",
    created_at: "2026-11-07T10:30:00Z",
    created_by: PRINCIPAL,
    updated_at: "2026-11-07T10:30:00Z",
    quantity: "56",
    unit: "盒",
    basis: "按 RULE-INV-1.0：安全库存 80盒 − 当前可用 24盒；近 7 天日均销售 12盒。",
    rule_version: "RULE-INV-1.0",
    snapshot_version: "wms-20261107-1024",
    source_as_of: "2026-11-07T10:24:00Z",
    valid_until: "2026-11-07T18:00:00Z",
    status: "Pending",
    status_label: "待确认",
    modification_reason: "按当前库存快照计算",
    confirmed_by: null,
    confirmed_name: null,
    confirmed_at: null,
    current_stock: "24",
    safety_stock: "80",
    can_confirm: true,
    can_apply: false,
    ...changes,
  };
}

export function approvalView(changes: Partial<Approval> = {}): Approval {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    approval_id: APPROVAL_ID,
    case_id: CASE_ID,
    recommendation_id: RECOMMENDATION_ID,
    recommendation_revision: "1",
    approval_number: "APP-1107-0248",
    version: "1",
    created_at: "2026-11-07T10:32:00Z",
    created_by: PRINCIPAL,
    updated_at: "2026-11-07T10:32:00Z",
    quantity: "56",
    unit: "盒",
    unit_price: "12",
    amount: "672",
    applicant_id: PRINCIPAL,
    applicant_name: "SIMULATED员工",
    approver_id: MANAGER,
    approver_name: "SIMULATED管理",
    original_flow: "ERP 门店补货审批",
    reason: "补足安全库存",
    valid_until: "2026-11-07T18:00:00Z",
    parameter_digest: "abc123",
    status: "Pending",
    status_label: "待审批",
    decision: null,
    decision_reason: null,
    decided_at: null,
    decided_by: null,
    decided_name: null,
    authority_ref: null,
    external_ref: "APVX-0001",
    resource_check: "中心仓可用库存 1,280 盒",
    submitted_at: "2026-11-07T10:32:00Z",
    timeliness: "AwaitingDecision",
    timeliness_label: "等待原审批岗位决定",
    can_decide: true,
    can_cancel: true,
    can_resubmit: false,
    current_stock: "24",
    safety_stock: "80",
    approved_quantity: null,
    ...changes,
  };
}

export function timelinessView(changes: Partial<Timeliness> = {}): Timeliness {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    approval_id: APPROVAL_ID,
    case_id: CASE_ID,
    recommendation_id: RECOMMENDATION_ID,
    state: "Expired",
    label: "审批已超过有效期",
    description: "审批已超过有效期，需要核对最新库存与数量后重新发起审批。",
    approval_number: "APP-1107-0248",
    approved_quantity: "56",
    current_stock: "24",
    safety_stock: "80",
    expires_at: "2026-11-07T10:00:00Z",
    parameter_digest: "abc123",
    current_digest: "def456",
    recovery_route: "I05",
    can_resubmit: true,
    checked_at: "2026-11-07T10:35:00Z",
    ...changes,
  };
}

import React from "react";
import { JSDOM } from "jsdom";
import { afterEach } from "node:test";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  BusinessAcceptanceView,
  BusinessObjectPage,
  CheckView,
  DifferenceView,
  DuplicateCheckView,
  ExecutionEventView,
  ExecutionRecordView,
  FulfillmentEventView,
  FulfillmentPage,
  FulfillmentView,
  PartialCompletionPage,
  ReceiptEvidenceView,
  RecoveryRecordView,
  SourceDocumentView,
  SubmissionView,
} from "../../apps/web/src/features/fulfillment/api";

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
export const MANAGER = "22222222-2222-4222-8222-222222222222";
export const CASE_ID = "48000000-0000-4000-8000-000000000248";
export const APPROVAL_ID = "68000000-0000-4000-8000-000000000248";
export const REQUEST_ID = "41000000-0000-4000-8000-000000000001";
export const DOCUMENT_ID = "42000000-0000-4000-8000-000000000001";
export const EVIDENCE_ID = "44000000-0000-4000-8000-000000000001";
export const FULFILLMENT_ID = "43000000-0000-4000-8000-000000000001";

const DIGEST = "a".repeat(64);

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
    screen_id: "I07",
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
  initialEntry = "/I07",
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

export function checkView(changes: Partial<CheckView> = {}): CheckView {
  return {
    name: "审批状态",
    detail: "原审批已批准",
    passed: true,
    ...changes,
  };
}

export function sourceDocumentView(
  changes: Partial<SourceDocumentView> = {},
): SourceDocumentView {
  return {
    document_id: DOCUMENT_ID,
    document_number: "DO-1107-0248",
    source_system: "SIMULATED-ERP",
    source_event_id: "EVT-1107-0248",
    source_version: "1",
    state: "PendingOutbound",
    state_label: "待出库",
    quantity: "56",
    unit: "盒",
    issued_at: "2026-11-07T10:31:00Z",
    ...changes,
  };
}

export function receiptEvidenceView(
  changes: Partial<ReceiptEvidenceView> = {},
): ReceiptEvidenceView {
  return {
    evidence_id: EVIDENCE_ID,
    request_id: REQUEST_ID,
    document_id: DOCUMENT_ID,
    source_event_id: "EVT-1107-0248",
    request_number: "REQ-1107-0248",
    input_summary: "维生素C片 56 盒 · 广州天河体育西店",
    output_summary: "单据 DO-1107-0248 已创建",
    result_at: "2026-11-07T10:31:00Z",
    checks: [
      { name: "原请求一致性", passed: true, detail: "幂等键与参数一致" },
      { name: "单据回读", passed: true, detail: "原系统回执可回读" },
    ],
    passed_count: 2,
    total_count: 2,
    integrity_state: "Complete",
    integrity_label: "完整",
    evidence_ref: "EV-1107-0248",
    ...changes,
  };
}

export function submissionView(
  changes: Partial<SubmissionView> = {},
): SubmissionView {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    request_id: REQUEST_ID,
    request_number: "REQ-1107-0248",
    version: "1",
    created_at: "2026-11-07T10:30:00Z",
    created_by: PRINCIPAL,
    updated_at: "2026-11-07T10:31:00Z",
    state: "Accepted",
    state_label: "已接收",
    case_id: CASE_ID,
    case_number: "INV-0248",
    approval_id: APPROVAL_ID,
    approval_number: "APP-1107-0248",
    approval_status: "Approved",
    approval_status_label: "已批准",
    approval_parameter_digest: DIGEST,
    approval_valid_until: "2027-12-08T10:00:00Z",
    approval_decided_at: "2026-11-07T10:20:00Z",
    approver_id: MANAGER,
    approver_name: "SIMULATED管理",
    sku: "SKU-100248",
    product_name: "维生素C片",
    store_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    store_name: "广州天河体育西店",
    quantity: "56",
    unit: "盒",
    unit_price: "12",
    amount: "672",
    current_stock: "24",
    current_stock_unit: "盒",
    stock_source_version: "wms-20261107-1024",
    idempotency_key: "submission-1",
    parameter_digest: DIGEST,
    attempt_count: 1,
    run_ref: "RUN-1107-0841",
    submitted_at: "2026-11-07T10:31:00Z",
    last_error_code: null,
    last_error_message: null,
    checks: [checkView()],
    can_submit: false,
    duplicate: false,
    document: sourceDocumentView(),
    latest_receipt: receiptEvidenceView(),
    ...changes,
  };
}

export function preparedSubmissionView(
  changes: Partial<SubmissionView> = {},
): SubmissionView {
  return submissionView({
    request_id: null,
    version: "0",
    state: "Prepared",
    state_label: "待提交",
    attempt_count: 0,
    run_ref: null,
    submitted_at: null,
    can_submit: true,
    duplicate: false,
    document: null,
    latest_receipt: null,
    ...changes,
  });
}

export function executionEventView(
  changes: Partial<ExecutionEventView> = {},
): ExecutionEventView {
  return {
    event_id: "45000000-0000-4000-8000-000000000001",
    sequence: "1",
    kind: "request.submitting",
    title: "请求已提交",
    detail: "已登记提交意图",
    state_label: "提交中",
    occurred_at: "2026-11-07T10:30:00Z",
    actor_id: PRINCIPAL,
    source_event_id: null,
    source_version: null,
    applied: true,
    evidence_ref: null,
    ...changes,
  };
}

export function executionRecordView(
  changes: Partial<ExecutionRecordView> = {},
): ExecutionRecordView {
  return {
    request: submissionView(),
    events: [
      executionEventView(),
      executionEventView({
        event_id: "45000000-0000-4000-8000-000000000002",
        sequence: "2",
        kind: "request.accepted",
        title: "原系统已接收",
        detail: "原系统返回唯一单据编号",
        state_label: "已接收",
      }),
    ],
    receipt: receiptEvidenceView(),
    ...changes,
  };
}

export function differenceView(
  changes: Partial<DifferenceView> = {},
): DifferenceView {
  return {
    difference_id: "46000000-0000-4000-8000-000000000001",
    difference_number: "DIFF-1107-0001",
    kind: "Quantity",
    kind_label: "数量差异",
    quantity: "26",
    unit: "盒",
    reason: "门店实收少于发运数量",
    status: "Pending",
    status_label: "待处理",
    responsible_id: MANAGER,
    responsible_name: "SIMULATED管理",
    created_at: "2026-11-07T11:00:00Z",
    resolved_at: null,
    source_flow: "WMS 履约差异处理",
    ...changes,
  };
}

export function fulfillmentEventView(
  changes: Partial<FulfillmentEventView> = {},
): FulfillmentEventView {
  return {
    event_id: "47000000-0000-4000-8000-000000000001",
    source_event_id: "EVT-SHIPPED-1",
    source_version: "1",
    kind: "shipped",
    kind_label: "运输中",
    shipped_quantity: "56",
    received_quantity: null,
    occurred_at: "2026-11-08T09:00:00Z",
    detail: "广州中心仓已完成出库并交付运输",
    applied: true,
    ignore_reason: null,
    ...changes,
  };
}

export function fulfillmentView(
  changes: Partial<FulfillmentView> = {},
): FulfillmentView {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    fulfillment_id: FULFILLMENT_ID,
    version: "1",
    fulfillment_number: "DO-1107-0248",
    request_id: REQUEST_ID,
    document_id: DOCUMENT_ID,
    document_number: "DO-1107-0248",
    case_id: CASE_ID,
    case_number: "INV-0248",
    sku: "SKU-100248",
    product_name: "维生素C片",
    store_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    store_name: "广州天河体育西店",
    warehouse: "广州中心仓",
    unit: "盒",
    ordered_quantity: "56",
    shipped_quantity: "56",
    received_quantity: "30",
    status: "PartiallyReceived",
    status_label: "部分签收",
    quality_state: "Verified",
    quality_label: "已核对",
    quality_note: null,
    expected_arrival: "2026-11-18T10:00:00Z",
    source_version: "4",
    source_system: "SIMULATED-WMS",
    responsible_id: MANAGER,
    responsible_name: "SIMULATED管理",
    cancel_requested: false,
    open_difference_count: 1,
    created_at: "2026-11-07T10:31:00Z",
    updated_at: "2026-11-08T11:00:00Z",
    last_event_at: "2026-11-08T11:00:00Z",
    differences: [differenceView()],
    events: [fulfillmentEventView()],
    can_receive: true,
    can_apply_difference: true,
    ...changes,
  };
}

export function fulfillmentPage(
  items: FulfillmentView[],
  total = items.length,
): FulfillmentPage {
  return {
    items,
    next_cursor: null,
    total,
    as_of: "2026-11-08T11:00:00Z",
  };
}

export function businessObjectPage(
  items: SubmissionView[],
  total = items.length,
): BusinessObjectPage {
  return {
    items,
    next_cursor: null,
    total,
    as_of: "2026-11-08T11:00:00Z",
  };
}

export function recoveryRecordView(
  changes: Partial<RecoveryRecordView> = {},
): RecoveryRecordView {
  return {
    record_id: "49000000-0000-4000-8000-000000000001",
    subject_type: "duplicate_check",
    subject_id: REQUEST_ID,
    reason: "核对幂等键与既有单据",
    result: "已核对：相同幂等键仅一笔业务记录",
    actor_id: PRINCIPAL,
    actor_name: "SIMULATED员工",
    created_at: "2026-11-08T11:10:00Z",
    ...changes,
  };
}

export function duplicateCheckView(
  changes: Partial<DuplicateCheckView> = {},
): DuplicateCheckView {
  return {
    request: submissionView(),
    documents: [sourceDocumentView()],
    events: [
      executionEventView(),
      executionEventView({
        event_id: "45000000-0000-4000-8000-000000000002",
        sequence: "2",
        kind: "request.accepted",
        title: "原系统已接收",
        detail: "原系统返回唯一单据编号",
        state_label: "已接收",
      }),
    ],
    same_key_count: 1,
    write_attempts: 1,
    duplicate: false,
    records: [],
    ...changes,
  };
}

export function businessAcceptanceView(
  changes: Partial<BusinessAcceptanceView> = {},
): BusinessAcceptanceView {
  return {
    run_ref: "RUN-1107-0841",
    execution_state: null,
    execution_label: "尚未取得",
    business_state: null,
    business_label: "已接收",
    metering_state: null,
    metering_label: "尚未取得",
    audit_state: null,
    audit_label: "已登记",
    not_available_reason: null,
    request: submissionView(),
    acceptance: null,
    evidence_refs: ["EV-1107-0248"],
    can_confirm: true,
    ...changes,
  };
}

export function partialCompletionPage(
  items: FulfillmentView[],
  pendingItems: string[],
): PartialCompletionPage {
  return {
    items,
    pending_items: pendingItems,
    as_of: "2026-11-08T11:00:00Z",
  };
}

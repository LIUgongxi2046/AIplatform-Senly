import React from "react";
import { JSDOM } from "jsdom";
import { afterEach } from "node:test";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  AppTablePage,
  AppTableView,
  LineageView,
  QualityRuleView,
  RecordPage,
  RecordView,
  RecoveryPage,
  RecoveryRecordView,
  SourceDependencyView,
  SourcePage,
  SourceSummaryView,
  SourceView,
  SyncBatchPage,
  SyncBatchView,
} from "../../apps/web/src/features/data/api";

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
    screen_id: "N01",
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
  initialEntry = "/N01",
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

export function sourceView(changes: Partial<SourceView> = {}): SourceView {
  return {
    source_id: "SRC-INV",
    name: "门店库存明细",
    kind: "REST_API",
    kind_label: "REST API",
    system: "ERP",
    owner_name: "陈嘉宁",
    scope: "广东 12 家门店",
    frequency: "每 5 分钟",
    watermark_field: "snapshot_at",
    key_fields: ["store_id", "product_id", "batch"],
    license: "ERP 内部数据授权",
    api_id: "connector/SRC-ERP-INV",
    credential_ref: "VAULT-DATA-SRC-ERP-INV",
    schema_version: "v1.4",
    last_batch_id: "BATCH-INV-1108-1010",
    status: "NORMAL",
    status_label: "正常",
    read_count: 64128,
    rejected_count: 0,
    validation_state: "PASSED",
    validation_label: "配置校验通过",
    validated_at: "2026-11-08T10:10:00Z",
    updated_at: "2026-11-08T10:10:00Z",
    version: "1",
    can_configure: true,
    ...changes,
  };
}

export function sourcePage(items: SourceView[], total = items.length): SourcePage {
  return {
    items,
    next_cursor: null,
    total,
    as_of: "2026-11-08T10:10:00Z",
  };
}

export function sourceSummary(
  changes: Partial<SourceSummaryView> = {},
): SourceSummaryView {
  return {
    counts: { NORMAL: 9, PARTIAL_FAILED: 1 },
    total: 10,
    incremental_batches: 2,
    quarantined_rows: 5,
    pending_changes: 0,
    as_of: "2026-11-08T10:10:00Z",
    ...changes,
  };
}

export function qualityRuleView(
  changes: Partial<QualityRuleView> = {},
): QualityRuleView {
  return {
    source_id: "SRC-INV",
    frequency: "每 5 分钟",
    watermark_field: "snapshot_at",
    key_fields: ["store_id", "product_id", "batch"],
    null_ratio_limit: "0",
    duplicate_ratio_limit: "0",
    maximum_age_seconds: 600,
    maximum_age_label: "10 分钟",
    deletion_policy: "依据源系统删除事件同步",
    updated_at: "2026-11-08T10:10:00Z",
    updated_by: PRINCIPAL,
    version: "1",
    ...changes,
  };
}

export function syncBatchView(
  changes: Partial<SyncBatchView> = {},
): SyncBatchView {
  return {
    batch_id: "BATCH-INV-1108-1010",
    source_id: "SRC-INV",
    source_name: "门店库存明细",
    source_protocol: "REST API",
    source_schema: "v1.4",
    source_owner: "陈嘉宁",
    mode: "增量",
    read: 64128,
    accepted: 64128,
    quarantined: 0,
    deduplicated: 0,
    status: "SUCCEEDED",
    status_label: "完成",
    started_at: "2026-11-08T10:10:00Z",
    finished_at: "2026-11-08T10:10:30Z",
    watermark: "2026-11-08 10:10:00",
    reason: "按源水位增量接收，计数核对一致",
    run_id: null,
    parent_batch_id: null,
    counts_reconciled: true,
    steps: [
      { label: "1 · 读取来源", detail: "ERP / v1.4", state: "已记录" },
      { label: "2 · Schema 与主键核查", detail: "store_id+product_id+batch", state: "已核查" },
      { label: "3 · 质量与授权范围", detail: "按源水位增量接收", state: "通过" },
      { label: "4 · 检查点与接收回执", detail: "接收 64128 行", state: "完成" },
    ],
    evidence: [],
    rejections: [],
    version: "1",
    ...changes,
  };
}

export function syncBatchPage(
  items: SyncBatchView[],
  total = items.length,
): SyncBatchPage {
  return {
    items,
    next_cursor: null,
    total,
    as_of: "2026-11-08T10:10:00Z",
    reconciliation: "每个批次满足：读取行数 = 接收行数 + 隔离行数 + 去重行数。",
  };
}

export function sourceDependencyView(
  changes: Partial<SourceDependencyView> = {},
): SourceDependencyView {
  return {
    source: sourceView(),
    consumers: [
      {
        consumer_id: "OBJ-STORE",
        name: "门店对象",
        kind: "对象",
        revision: "v2.1",
        owner_name: "赵诚",
        open_work_ref: null,
        impact: "字段兼容，按当前版本读取",
      },
    ],
    changes: [],
    batches: [syncBatchView()],
    as_of: "2026-11-08T10:10:00Z",
    ...changes,
  };
}

export function lineageView(changes: Partial<LineageView> = {}): LineageView {
  return {
    nodes: [
      {
        node_id: "SRC-INV",
        label: "门店库存明细",
        kind: "数据来源",
        detail: "v1.4",
        status: "正常",
      },
      {
        node_id: "OBJ-STORE",
        label: "门店对象",
        kind: "对象",
        detail: "v2.1",
        status: "字段兼容，按当前版本读取",
      },
    ],
    edges: [
      {
        source: "SRC-INV",
        target: "OBJ-STORE",
        label: "供给",
        cardinality: "1:N",
        constraint: "按当前发布版本与授权范围读取",
      },
    ],
    instances: [],
    changes: [],
    as_of: "2026-11-08T10:10:00Z",
    ...changes,
  };
}

export function appTableView(
  changes: Partial<AppTableView> = {},
): AppTableView {
  return {
    table_id: "DB-STORE-REPORT",
    name: "门店日报",
    owner_name: "李晓晴",
    scope: "广东 12 家门店",
    source_id: "SRC-SALES",
    source_name: "门店销售汇总",
    version: "v1.0",
    record_count: 3,
    field_count: 5,
    primary_key: "report_id",
    row_policy: "record.organization = user.organization",
    fields: [
      { name: "report_id", type: "string", required: true, description: "记录编号" },
      { name: "store_id", type: "string", required: true, description: "门店" },
      { name: "report_date", type: "date", required: true, description: "日期" },
      { name: "net_sales", type: "number", required: true, description: "净销售额" },
      { name: "status", type: "string", required: true, description: "状态" },
    ],
    updated_at: "2026-11-08T10:10:00Z",
    ...changes,
  };
}

export function appTablePage(items: AppTableView[]): AppTablePage {
  return { items, as_of: "2026-11-08T10:10:00Z" };
}

export function recordView(changes: Partial<RecordView> = {}): RecordView {
  return {
    record_id: "REP-2400",
    table_id: "DB-STORE-REPORT",
    values: {
      report_id: "REP-2400",
      store_id: "GZ-TH-0248",
      report_date: "2026-11-07",
      net_sales: "86420",
      status: "待复核",
    },
    status: "待复核",
    source_version: "v1.0",
    version: "1",
    updated_at: "2026-11-08T10:10:00Z",
    ...changes,
  };
}

export function recordPage(items: RecordView[]): RecordPage {
  return {
    items,
    total: items.length,
    as_of: "2026-11-08T10:10:00Z",
    fields: appTableView().fields,
  };
}

export function recoveryRecordView(
  changes: Partial<RecoveryRecordView> = {},
): RecoveryRecordView {
  return {
    recovery_id: "REC-20261108-AB12CD",
    run_id: "58000000-0000-4000-8000-000000000001",
    task_title: "经营指标同步",
    execution_status: "Failed",
    business_status: "同步未完成",
    decision: "CONTINUE",
    decision_label: "继续验证",
    reason: "已核对原 Run 与业务回执",
    checked: true,
    created_at: "2026-11-08T10:20:00Z",
    created_by: PRINCIPAL,
    ...changes,
  };
}

export function recoveryPage(
  changes: Partial<RecoveryPage> = {},
): RecoveryPage {
  return {
    runs: [
      {
        run_id: "58000000-0000-4000-8000-000000000001",
        purpose: "经营指标同步",
        execution_status: "Failed",
        business_state: "同步未完成",
        started_at: "2026-11-08T10:00:00Z",
      },
    ],
    records: [],
    as_of: "2026-11-08T10:10:00Z",
    ...changes,
  };
}

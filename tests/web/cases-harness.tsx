import React from "react";
import { createServer } from "node:http";
import { JSDOM } from "jsdom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ViewContext } from "../../apps/web/src/app/context";

export const environmentId = "00000000-0000-4000-8000-000000000001";
export const organizationId = "00000000-0000-4000-8000-000000000002";
export const principalId = "00000000-0000-4000-8000-000000000003";
export const caseId = "00000000-0000-4000-8000-000000000010";
export const handoffId = "00000000-0000-4000-8000-000000000020";
export const workItemId = "00000000-0000-4000-8000-000000000030";

export const context: ViewContext = {
  principal_id: principalId,
  environment_id: environmentId,
  organization_id: organizationId,
  policy_version: "1",
  screen_id: "C10",
  object_id: null,
  object_version: null,
  session_id: "SIMULATED-session",
  request_epoch: 1,
  scope_id: "SIMULATED-scope",
  scope_version: "1",
  membership_id: "SIMULATED-membership",
  position_id: "SIMULATED-position",
  purpose: "SIMULATED-FR30",
  scope_source: "SESSION",
};

export function makeApi() {
  return new ApiClient(() => "SIMULATED-csrf");
}

export function baseCase(overrides: Record<string, unknown> = {}) {
  return {
    environment_id: environmentId,
    organization_id: organizationId,
    case_id: caseId,
    version: "3",
    created_at: "2026-11-17T00:00:00Z",
    created_by: principalId,
    updated_at: "2026-11-17T01:00:00Z",
    case_type: "finance_discrepancy",
    title: "重复扣款财务核对",
    owner_id: principalId,
    status: "InProgress",
    priority: "High",
    deadline_at: "2026-11-17T09:00:00Z",
    authority: "PLATFORM_CASE",
    source_system_id: null,
    external_case_id: null,
    business_state: {
      authority: "PLATFORM_CASE",
      object_id: caseId,
      state: "InProgress",
      version: "3",
      evidence_refs: ["urn:senly:simulation:source:1"],
      not_applicable_reason: null,
    },
    completion_rule_id: "00000000-0000-4000-8000-000000000040",
    source_refs: ["urn:senly:simulation:source:1"],
    run_ids: [],
    ...overrides,
  };
}

export function baseHandoff(overrides: Record<string, unknown> = {}) {
  return {
    environment_id: environmentId,
    organization_id: organizationId,
    handoff_id: handoffId,
    version: "1",
    created_at: "2026-11-17T00:00:00Z",
    created_by: principalId,
    updated_at: "2026-11-17T01:00:00Z",
    case_id: caseId,
    sender_id: principalId,
    receiver_id: principalId,
    receiver_role: "物流服务",
    scope_ref: "00000000-0000-4000-8000-000000000050",
    deadline_at: "2026-11-17T09:00:00Z",
    status: "AwaitingReceipt",
    reason: "需要物流岗位核查运输状态",
    result_refs: ["物流节点记录 3 条"],
    received_at: null,
    decision_ref: null,
    ...overrides,
  };
}

export function baseWorkItem(overrides: Record<string, unknown> = {}) {
  return {
    environment_id: environmentId,
    organization_id: organizationId,
    work_item_id: workItemId,
    version: "1",
    created_at: "2026-11-17T00:00:00Z",
    created_by: principalId,
    updated_at: "2026-11-17T01:00:00Z",
    case_id: caseId,
    owner_id: principalId,
    title: "物流节点核查",
    status: "InProgress",
    required: true,
    result_ref: null,
    deadline_at: "2026-11-17T09:00:00Z",
    ...overrides,
  };
}

export function baseNotification(overrides: Record<string, unknown> = {}) {
  return {
    environment_id: environmentId,
    organization_id: organizationId,
    notification_id: "00000000-0000-4000-8000-000000000060",
    version: "1",
    created_at: "2026-11-17T00:00:00Z",
    updated_at: "2026-11-17T00:00:00Z",
    case_id: caseId,
    event_id: "00000000-0000-4000-8000-000000000061",
    event_type: "createCase",
    recipient_id: principalId,
    purpose: "SIMULATED-FR30",
    status: "Pending",
    title: "新建事项 · 待送达",
    delivery_ref: null,
    receipt_ref: null,
    ...overrides,
  };
}

export function baseWorkbench(
  profile: Record<string, unknown>,
  overrides: Record<string, unknown> = {},
) {
  return {
    case: baseCase(),
    mode: profile.mode,
    profile,
    work_items: [baseWorkItem()],
    handoffs: [baseHandoff()],
    notifications: [baseNotification()],
    timeline: [
      {
        entry_id: caseId,
        at: "2026-11-17T00:00:00Z",
        kind: "createCase",
        actor_id: principalId,
        title: "新建事项",
        detail: "重复扣款财务核对",
        status: "AwaitingAssignment",
      },
    ],
    allowed_actions: [
      "case.read",
      "case.decide",
      "case.dispose",
      "case.receive",
      "case.complete",
      "case.countersign",
      "case.update",
      "case.stage",
      "handoff.accept",
      "handoff.return",
      "handoff.create",
      "notification.read",
      "work_item.read",
      "handoff.read",
    ],
    can_read_work_items: true,
    can_read_handoffs: true,
    ...overrides,
  };
}

export function financeProfile(overrides: Record<string, unknown> = {}) {
  return {
    mode: "finance_discrepancy",
    stage: "InProgress",
    decision: null,
    period: "2026年10月",
    entity: "广东运营中心",
    statement_ref: "BILL-202610-086",
    statement_version: "1",
    source_amount: "128460.00",
    statement_amount: "128680.00",
    difference_amount: "220.00",
    difference_reason: "2 笔运费归属待核查",
    quality_state: "Passed",
    check_items: [
      {
        name: "运费归属",
        source_location: "账单第 4 页",
        fact: "2 笔运费跨账期",
        owner: principalId,
      },
    ],
    disposal_items: [
      {
        object_name: "运费凭证",
        expected: "运输费用凭证 2 份",
        boundary: "本账期",
        verified: false,
      },
    ],
    original_approval_ref: "FIN-APP-1107-028",
    disposal: null,
    receipt_state: "Pending",
    ...overrides,
  };
}

export function investigationProfile(overrides: Record<string, unknown> = {}) {
  return {
    mode: "investigation",
    stage: "InProgress",
    decision: null,
    object_type: "order",
    query_scope: "订单 ORD-1106-24816",
    filters: { store: "SIMULATED-store" },
    data_as_of: "2026-11-17T00:00:00Z",
    snapshot_ref: "urn:senly:simulation:investigation:1",
    object_ids: ["ORD-1106-24816"],
    conclusion: "运输节点更新延迟",
    plan_options: ["联系物流复核", "等待更新", "转交主管"],
    selected_plan: "联系物流复核",
    resource_constraint: "今天 16:00 前反馈",
    ...overrides,
  };
}

export function hrProfile(overrides: Record<string, unknown> = {}) {
  return {
    mode: "hr_service",
    stage: "人力处理",
    decision: null,
    request_type: "在职证明",
    applicant: "李晓晴",
    applicant_id: principalId,
    organization: "广东运营中心",
    purpose: "个人事务",
    policy: "员工服务管理办法 v2.1",
    delivery_method: "电子文件",
    material_scope: "本人身份与在职信息",
    materials: [
      {
        name: "本人身份与在职信息",
        source: "身份目录",
        version: "v1",
        delivery_condition: "本人申请且用途有效",
      },
    ],
    process_ref: "HR-1107-026",
    stages: [
      {
        stage: "主管处理",
        owner_id: principalId,
        result: "已同意",
        at: "2026-11-17T00:00:00Z",
        deadline_at: "2026-11-18T00:00:00Z",
        evidence_refs: [],
      },
    ],
    supplement_request: null,
    receipt_state: "Pending",
    ...overrides,
  };
}

export function legalProfile(overrides: Record<string, unknown> = {}) {
  return {
    mode: "legal_material",
    stage: "countersign",
    decision: null,
    material_name: "年度服务合同续签材料",
    purpose: "合同专业复核",
    version: "v1.3",
    policy_basis: "采购合同管理办法 v3.0",
    clauses: ["第 4 条", "第 8 条", "第 12 条"],
    pending_check: "服务范围与付款条件",
    professional_owner: principalId,
    checks: [
      {
        item: "服务范围",
        location: "第 4 条",
        fact: "范围与原合同一致",
        owner: principalId,
      },
    ],
    required_signers: ["法务", "行政"],
    signatures: [
      {
        role: "法务",
        material_version: "v1.3",
        decision: "Approved",
        evidence_refs: ["urn:senly:simulation:signature:legal"],
        signed_at: "2026-11-17T00:00:00Z",
        signature_ref: "00000000-0000-4000-8000-000000000070",
      },
      {
        role: "行政",
        material_version: "v1.3",
        decision: "Approved",
        evidence_refs: ["urn:senly:simulation:signature:admin"],
        signed_at: "2026-11-17T00:00:00Z",
        signature_ref: "00000000-0000-4000-8000-000000000071",
      },
    ],
    countersign_ref: "urn:senly:cases:countersign:1",
    receiver_id: null,
    body: "合同正文",
    receipt_state: "Pending",
    ...overrides,
  };
}

export async function renderCasesPage(
  element: React.ReactElement,
  route: (url: URL) => unknown,
  initialPath = "/",
) {
  const server = createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://127.0.0.1");
    response.setHeader("Content-Type", "application/json");
    try {
      response.end(JSON.stringify(route(url)));
    } catch (error) {
      console.error("cases harness route failure", url.pathname, error);
      response.statusCode = 500;
      response.end(
        JSON.stringify({
          code: "TEST_ROUTE_UNAVAILABLE",
          request_id: "SIMULATED-request",
          message: "测试路由未登记",
          recovery_action: "READ_CURRENT",
          retryable: false,
          related_refs: [],
        }),
      );
    }
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (!address || typeof address === "string")
    throw new Error("测试服务未取得端口");
  const origin = `http://127.0.0.1:${address.port}`;
  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    url: origin + initialPath,
    pretendToBeVisual: true,
  });
  Object.assign(globalThis, {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    Element: dom.window.Element,
    MutationObserver: dom.window.MutationObserver,
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);
  const { configure, render, screen, cleanup, waitFor } = await import(
    "@testing-library/react"
  );
  configure({ asyncUtilTimeout: 10000 });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const result = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialPath]}>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
  return {
    ...result,
    screen,
    waitFor,
    close: () => {
      cleanup();
      client.clear();
      server.closeAllConnections();
      server.close();
      globalThis.fetch = originalFetch;
    },
  };
}

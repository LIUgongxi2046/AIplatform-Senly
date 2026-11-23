import type { ReactElement } from "react";
import React from "react";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { JSDOM } from "jsdom";
import { MemoryRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiClient } from "../../apps/web/src/lib/api";

export const id = (value: number) =>
  `00000000-0000-4000-8000-${String(value).padStart(12, "0")}`;

export function context(screenId: string) {
  return {
    principal_id: id(1),
    environment_id: id(5),
    organization_id: id(2),
    policy_version: "1",
    screen_id: screenId,
    object_id: null,
    object_version: null,
    session_id: null,
    request_epoch: 1,
    scope_id: id(7),
    scope_version: "1",
    membership_id: id(3),
    position_id: id(4),
    purpose: "SIMULATED管理",
  };
}

export interface Harness {
  origin: string;
  requests: { path: string; search: string; method: string; body: unknown }[];
  cleanup: () => void;
}

export async function startServer(
  handler: (
    request: {
      path: string;
      search: string;
      method: string;
      body: unknown;
    },
    respond: (body: unknown, status?: number) => void,
  ) => boolean,
): Promise<Harness> {
  const requests: Harness["requests"] = [];
  const server = createServer(async (request, response) => {
    const url = new URL(request.url ?? "", "http://localhost");
    let body: unknown = null;
    if (request.method !== "GET") {
      const chunks: Buffer[] = [];
      for await (const chunk of request) chunks.push(Buffer.from(chunk));
      const text = Buffer.concat(chunks).toString("utf8");
      body = text ? JSON.parse(text) : null;
    }
    const entry = {
      path: url.pathname,
      search: url.search,
      method: request.method ?? "GET",
      body,
    };
    requests.push(entry);
    let responded = false;
    const respond = (value: unknown, status = 200) => {
      responded = true;
      response.statusCode = status;
      response.setHeader("Content-Type", "application/json");
      response.end(JSON.stringify(value));
    };
    if (!handler(entry, respond)) {
      response.statusCode = 404;
      response.end();
    }
    if (!responded && !response.writableEnded) {
      response.statusCode = 404;
      response.end();
    }
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  return {
    origin,
    requests,
    cleanup: () => {
      server.closeAllConnections();
      server.close();
    },
  };
}

export interface Mounted {
  screen: ReturnType<typeof import("@testing-library/react").within>;
  fireEvent: typeof import("@testing-library/react").fireEvent;
  waitFor: typeof import("@testing-library/react").waitFor;
  cleanup: () => void;
}

export async function mount(
  origin: string,
  element: ReactElement,
): Promise<Mounted> {
  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    url: origin,
    pretendToBeVisual: true,
  });
  Object.assign(globalThis, {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    Element: dom.window.Element,
    MutationObserver: dom.window.MutationObserver,
    requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
    cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);
  const testing = await import("@testing-library/react");
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  });
  testing.render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
  return {
    screen: testing.within(dom.window.document.body),
    fireEvent: testing.fireEvent,
    waitFor: testing.waitFor,
    cleanup: () => {
      testing.cleanup();
      client.clear();
      globalThis.fetch = originalFetch;
      dom.window.close();
    },
  };
}

export function api() {
  return new ApiClient(() => "SIMULATED-csrf");
}

export function params(values: Record<string, string> = {}) {
  return new URLSearchParams(values);
}

export function modelFixture(name = "SIMULATED模型服务") {
  return {
    environment_id: id(5),
    organization_id: id(2),
    model_id: id(6),
    version: "1",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(1),
    updated_at: "2026-01-01T00:00:00Z",
    name,
    owner_id: id(1),
    revision: "1",
    status: "Draft",
    verification_state: "NOT_RUN",
    verification_ref: null,
    verification_revision: null,
    active_configuration: null,
    exit_plan: null,
    last_access_request_ref: null,
    impact_snapshot_ref: null,
    definition: {
      provider: "SIMULATED提供方",
      model_version: "SIMULATED-v1",
      endpoint_ref: id(8),
      region: "SIMULATED区域",
      credential_ref: id(9),
      auth_policy_ref: id(10),
      capabilities: [
        {
          name: "LLM",
          input_schema_ref: id(11),
          output_schema_ref: id(12),
          limits_ref: id(13),
        },
      ],
      input_limits_ref: id(14),
      output_limits_ref: id(15),
      usage_schema_ref: id(16),
      usage_mapping_ref: id(17),
      pricing_version: id(18),
      native_unit: "token",
      data_policy_ref: id(19),
      retention_policy_id: id(20),
      service_objective_ref: id(21),
      timeout_ms: 5000,
    },
  };
}

export function usageFixture() {
  return {
    model_id: id(6),
    calls: 3,
    input_tokens: "120",
    output_tokens: "30",
    confirmed_amount: "1.25",
    reserved_amount: "0.50",
    unknown_calls: 0,
    pending_calls: 0,
    currency: "CNY",
    average_latency_ms: null,
    as_of: "2026-01-01T00:00:00Z",
  };
}

export function scopeFixture() {
  return {
    schema_version: "1.0.0",
    environment_id: id(5),
    organization_id: id(2),
    scope_id: id(40),
    parent_scope_id: null,
    scope_kind: "COST_CENTER",
    subject_ref: id(41),
    currency: "CNY",
    limit_amount: "20000.00000000",
    confirmed_amount: "12680.00000000",
    reserved_amount: "186.20000000",
    state: "Active",
    valid_from: "2026-01-01T00:00:00Z",
    valid_until: "2026-12-31T00:00:00Z",
    approval_ref: id(42),
    approved_by: id(43),
    approved_at: "2026-01-01T00:00:00Z",
    latest_adjustment_ref: id(44),
    version: "2",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(1),
    updated_at: "2026-01-01T00:00:00Z",
  };
}

export function adjustmentFixture() {
  return {
    schema_version: "1.0.0",
    environment_id: id(5),
    organization_id: id(2),
    adjustment_id: id(45),
    scope_id: id(40),
    expected_scope_version: "2",
    requested_limit_amount: "2000.00000000",
    currency: "CNY",
    valid_from: "2026-01-01T00:00:00Z",
    valid_until: "2026-12-31T00:00:00Z",
    reason: "SIMULATED预算追加",
    evidence_refs: [id(46)],
    state: "Pending",
    reviewed_by: null,
    reviewed_at: null,
    approval_ref: null,
    review_reason: null,
    version: "1",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(1),
    updated_at: "2026-01-01T00:00:00Z",
  };
}

export function rotationFixture() {
  return {
    rotation_id: id(50),
    definition: {
      model_id: id(6),
      environment: "PRODUCTION",
      credential_ref: id(9),
      rotation_version: "secret-v202611",
      service_owner: "孙睿",
      verification_task: "CHECK-MDL-GENERAL-01",
      recovery_condition: "当前版本鉴权、组织范围与路由回归通过",
      reason: "SIMULATED轮换",
    },
    expected_model_version: "1",
    status: "RotationPending",
    created_by: id(1),
    created_at: "2026-01-01T00:00:00Z",
    verified_by: null,
    verified_at: null,
    verification_result: null,
    verification_ref: null,
    recovered_by: null,
    recovered_at: null,
    version: "1",
  };
}

export function accessFixture() {
  return {
    access_id: id(60),
    definition: {
      model_id: id(6),
      model_revision: 1,
      consumer_kind: "APPLICATION",
      consumer_id: id(61),
      application_id: id(62),
      environment: "PRODUCTION",
      purpose: "SIMULATED管理",
      actions: ["model.call"],
      scope_ref: id(63),
      budget_scope_id: id(40),
      quota_policy_ref: id(64),
      valid_from: "2026-01-01T00:00:00Z",
      expires_at: "2026-12-31T00:00:00Z",
      reason: "SIMULATED授权申请",
    },
    status: "Pending",
    requested_by: id(1),
    requested_at: "2026-01-01T00:00:00Z",
    decided_by: null,
    decided_at: null,
    decision_reason: null,
    revoked_by: null,
    revoked_at: null,
    revocation_reason: null,
    version: "1",
  };
}

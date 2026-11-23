import React from "react";
import { JSDOM } from "jsdom";
import { MemoryRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ComponentType } from "react";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type { ViewContext } from "../../apps/web/src/app/context";
import type { ApiClient } from "../../apps/web/src/lib/api";

const id = (value: number) =>
  `00000000-0000-4000-8000-${String(value).padStart(12, "0")}`;

export const sampleContext: ViewContext = {
  principal_id: id(1),
  environment_id: id(2),
  organization_id: id(3),
  policy_version: "1",
  screen_id: "S01",
  object_id: null,
  object_version: null,
  session_id: null,
  request_epoch: 0,
  scope_id: id(4),
  scope_version: "1",
  membership_id: id(5),
  position_id: id(6),
  purpose: "SIMULATED-FR31",
  scope_source: "SESSION",
};

export interface FakeApi {
  calls: string[];
  api: ApiClient;
}

export function fakeApi(
  responses: Record<string, unknown>,
  downloads: Record<string, string> = {},
): FakeApi {
  const calls: string[] = [];
  const api = {
    read: async (path: string) => {
      calls.push(path);
      if (!(path in responses)) throw new Error("未登记的读取路径 " + path);
      return responses[path];
    },
    write: async (path: string) => {
      calls.push(path);
      if (!(path in responses)) throw new Error("未登记的写入路径 " + path);
      return responses[path];
    },
    response: async (path: string) => {
      calls.push(path);
      if (!(path in downloads)) throw new Error("未登记的下载路径 " + path);
      return new Response(downloads[path], { status: 200 });
    },
  } as unknown as ApiClient;
  return { calls, api };
}

export interface Rendered {
  dom: JSDOM;
  dispose: () => void;
}

export async function installDom(): Promise<JSDOM> {
  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    url: "http://127.0.0.1/#/S01",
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
  return dom;
}

export async function renderPage(
  Page: ComponentType<ScreenProps>,
  api: ApiClient,
  params: Record<string, string> = {},
) {
  const { render } = await import("@testing-library/react");
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });
  const search = new URLSearchParams(params);
  const view = render(
    React.createElement(
      QueryClientProvider,
      { client },
      React.createElement(
        MemoryRouter,
        null,
        React.createElement(Page, {
          api,
          context: sampleContext,
          params: search,
          workbench: "developer",
        }),
      ),
    ),
  );
  return { ...view, client };
}

export function skillView(overrides: Record<string, unknown> = {}) {
  return {
    environment_id: id(2),
    organization_id: id(3),
    skill_id: id(10),
    version: "1",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(1),
    updated_at: "2026-01-01T00:00:00Z",
    name: "SIMULATED代码变更与合并检查",
    owner_id: id(1),
    revision: "1",
    asset_revision_id: id(11),
    status: "Draft",
    checksum: "a".repeat(64),
    manifest_ref: null,
    evaluation_ref: null,
    import_ref: null,
    export_result_ref: null,
    delivery_result_ref: null,
    definition: {
      purpose: "SIMULATED代码变更审查",
      allowed_roles: ["研发工程师"],
      instruction_ref: id(12),
      input_schema_ref: id(13),
      output_schema_ref: id(14),
      precondition_ref: id(15),
      workflow_ref: id(16),
      human_decision_ref: id(17),
      tool_versions: [],
      model_versions: [],
      knowledge_manifest: null,
      context_profile_ref: id(18),
      required_permissions: [],
      budget_scope_id: id(19),
      completion_rule: id(20),
      exception_rule_ref: id(21),
      output_template_ref: id(22),
      supporting_files: [],
      business_evidence_refs: [],
      sample_refs: [],
    },
    ...overrides,
  };
}

export function contextView(overrides: Record<string, unknown> = {}) {
  return {
    environment_id: id(2),
    organization_id: id(3),
    profile_id: id(18),
    version: "1",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(1),
    updated_at: "2026-01-01T00:00:00Z",
    name: "SIMULATED代码变更上下文",
    owner_id: id(1),
    revision: "1",
    asset_revision_id: id(30),
    status: "Draft",
    checksum: "b".repeat(64),
    manifest_ref: null,
    evaluation_ref: null,
    import_ref: null,
    export_result_ref: null,
    delivery_result_ref: null,
    definition: {
      purpose: "SIMULATED代码变更上下文",
      allowed_roles: ["研发工程师"],
      access_scope_ref: id(31),
      resource_versions: [],
      source_use_policy_ref: id(32),
      freshness_policy_ref: id(33),
      retention_policy_id: id(34),
      citation_policy_ref: id(35),
      sensitive_policy_ref: id(36),
      task_state_policy_ref: id(37),
      memory_policy_ref: null,
      budget_scope_id: id(38),
      max_context_tokens: 32000,
      output_reserved_tokens: 4000,
    },
    ...overrides,
  };
}

export function artifactView(overrides: Record<string, unknown> = {}) {
  return {
    environment_id: id(2),
    organization_id: id(3),
    artifact_id: id(40),
    version: "1",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(1),
    updated_at: "2026-01-01T00:00:00Z",
    owner_id: id(1),
    artifact_version: "1",
    asset_revision_id: id(41),
    status: "Published",
    purpose: "SIMULATED门店经营日报",
    object_ref: id(42),
    source_run_id: id(43),
    template_ref: null,
    source_refs: [],
    media_type: "text/markdown",
    checksum: "c".repeat(64),
    retention_policy_id: id(44),
    license_ref: id(45),
    validation_state: "Passed",
    review_state: "Approved",
    review_ref: id(46),
    export_result_ref: null,
    delivery_result_ref: null,
    ...overrides,
  };
}

export function deliveryView(overrides: Record<string, unknown> = {}) {
  return {
    environment_id: id(2),
    organization_id: id(3),
    delivery_id: id(50),
    origin_kind: "ARTIFACT",
    origin_resource_id: id(41),
    origin_revision: "1",
    artifact_id: id(40),
    artifact_version: "1",
    run_id: id(43),
    receiver_id: id(1),
    purpose: "SIMULATED-FR31",
    status: "Delivered",
    result_state: "Known",
    source_receipt_ref: "SIMULATED-DELIVERY-1",
    delivered_at: "2026-01-01T00:00:00Z",
    received_at: null,
    received_by: null,
    decision_ref: null,
    evidence_refs: [],
    result_ref: "SIMULATED-DELIVERY-1",
    error: null,
    ...overrides,
  };
}

export function packageView(overrides: Record<string, unknown> = {}) {
  return {
    format_version: "1.0.0",
    kind: "SKILL",
    source_environment_id: id(2),
    source_organization_id: id(3),
    skill_id: id(10),
    version: "1",
    owner: id(1),
    name: "SIMULATED代码变更与合并检查",
    purpose: "SIMULATED代码变更审查",
    allowed_roles: ["研发工程师"],
    instruction_ref: id(12),
    input_schema_ref: id(13),
    output_schema_ref: id(14),
    precondition_ref: id(15),
    workflow_ref: id(16),
    human_decision_ref: id(17),
    tool_versions: [],
    model_versions: [],
    knowledge_manifest: null,
    context_profile_ref: id(18),
    required_permissions: [],
    budget_scope_id: id(19),
    completion_rule: id(20),
    exception_rule_ref: id(21),
    output_template_ref: id(22),
    supporting_files: [],
    business_evidence_refs: [],
    sample_refs: [],
    evaluation_ref: null,
    checksum: "a".repeat(64),
    context_profile: contextView(),
    entrypoint: "SKILL.md",
    files: [
      {
        path: "SKILL.md",
        resource_id: id(10),
        resource_version: "1",
        media_type: "text/markdown",
        encoding: "UTF8",
        content: "# SIMULATED代码变更与合并检查\n\nSIMULATED说明",
        byte_length: "48",
        checksum: "d".repeat(64),
        license_ref: id(0),
      },
      {
        path: "templates/result.md",
        resource_id: id(10),
        resource_version: "1",
        media_type: "text/markdown",
        encoding: "UTF8",
        content: "# {{merge_request}} 代码审查",
        byte_length: "25",
        checksum: "e".repeat(64),
        license_ref: id(0),
      },
    ],
    ...overrides,
  };
}

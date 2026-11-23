import React from "react";
import type { ComponentType } from "react";
import { JSDOM } from "jsdom";
import assert from "node:assert/strict";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type { ViewContext } from "../../apps/web/src/app/context";
import { screens } from "../../apps/web/src/features/knowledge/screens";

const dom = new JSDOM("<!doctype html><html><body></body></html>", {
  url: "http://localhost/",
  pretendToBeVisual: true,
});
Object.assign(globalThis, {
  window: dom.window,
  document: dom.window.document,
  HTMLElement: dom.window.HTMLElement,
  Element: dom.window.Element,
  Node: dom.window.Node,
  File: dom.window.File,
  FileReader: dom.window.FileReader,
  FormData: dom.window.FormData,
  MutationObserver: dom.window.MutationObserver,
  requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
  cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
  IS_REACT_ACT_ENVIRONMENT: true,
});

const { configure, render, cleanup, waitFor, fireEvent } = await import(
  "@testing-library/react"
);
configure({ asyncUtilTimeout: 5000 });
export { cleanup, fireEvent, waitFor };

export interface RequestRecord {
  url: string;
  method: string;
  key: string | null;
  body: unknown;
}

export interface StubResponse {
  status?: number;
  body: unknown;
}

export type StubHandler = (request: RequestRecord) => StubResponse | Promise<StubResponse>;

export interface ScreenHarness {
  container: HTMLElement;
  calls: RequestRecord[];
  props: ScreenProps;
  unmount: () => void;
}

export async function renderKnowledgeScreen(
  screenId: string,
  handler: StubHandler,
  parameters: Record<string, string> = {},
): Promise<ScreenHarness> {
  const loader = screens[screenId];
  assert.ok(loader, `页面未注册：${screenId}`);
  const module = await loader();
  const calls: RequestRecord[] = [];
  const csrf = "SIMULATED-CSRF";
  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const request: RequestRecord = {
      url,
      method: init?.method ?? "GET",
      key: new Headers(init?.headers).get("Idempotency-Key"),
      body: init?.body ? JSON.parse(String(init.body)) : null,
    };
    calls.push(request);
    const response = await handler(request);
    return new Response(JSON.stringify(response.body), {
      status: response.status ?? 200,
      headers: { "Content-Type": "application/json" },
    });
  };
  const client = new ApiClient(() => csrf);
  const context: ViewContext = {
    principal_id: "30000000-0000-4000-8000-000000000001",
    environment_id: "10000000-0000-4000-8000-000000000001",
    organization_id: "20000000-0000-4000-8000-000000000001",
    policy_version: "1",
    screen_id: screenId,
    object_id: null,
    object_version: null,
    session_id: null,
    request_epoch: 1,
  };
  const params = new URLSearchParams(parameters);
  const props: ScreenProps = {
    context,
    api: client,
    params,
    workbench: "employee",
  };
  const Component = module.default as ComponentType<ScreenProps>;
  const view = render(React.createElement(Component, props));
  return {
    container: view.container,
    calls,
    props,
    unmount: view.unmount,
  };
}

export function text(container: ParentNode): string {
  return (container.textContent ?? "").replace(/\s+/g, " ").trim();
}

export function errorEnvelope(status: number, message: string) {
  return {
    status,
    body: {
      code: status === 403 ? "KNOWLEDGE_DENIED" : "KNOWLEDGE_ERROR",
      request_id: "90000000-0000-4000-8000-000000000001",
      message,
      recovery_action: "READ_CURRENT",
      retryable: false,
      related_refs: [],
    },
  };
}

export const documentView = {
  environment_id: "10000000-0000-4000-8000-000000000001",
  organization_id: "20000000-0000-4000-8000-000000000001",
  doc_id: "40000000-0000-4000-8000-000000000001",
  scope: "ENTERPRISE" as const,
  owner_id: "30000000-0000-4000-8000-000000000001",
  owner_name: "李晓晴",
  title: "门店运营手册",
  category: "运营手册",
  department_id: null,
  department_label: "广东运营中心",
  classification: "internal",
  folder: "运营手册",
  tags: ["运营", "已审核"],
  status: "Published" as const,
  review_state: "Approved" as const,
  parse_state: "Ready" as const,
  index_state: "Ready" as const,
  doc_version: "2",
  published_version: "2",
  source_name: "门店运营手册.md",
  source_version: "v3.3",
  source_locator: "正文",
  source_import_id: null,
  valid_from: "2026-11-01T00:00:00Z",
  valid_until: "2027-10-31T00:00:00Z",
  search_enabled: true,
  download_enabled: true,
  allowed_roles: "运营岗位，运营主管",
  license: "企业内部使用",
  submission_id: null,
  body: "# 门店运营手册\n\n## 每日工作时间表\n\n责任人：周敏。\n\n## 经营日报核查\n\n经营日报由运营主管复核。",
  published_at: "2026-11-08T02:00:00Z",
  created_at: "2026-11-01T02:00:00Z",
  updated_at: "2026-11-08T02:00:00Z",
  can_edit: true,
  can_review: true,
  can_publish: true,
};

export const documentSummary = {
  total: 1,
  draft: 0,
  pending: 0,
  returned: 0,
  published: 1,
  revoked: 0,
};

export const documentPage = {
  items: [documentView],
  next_cursor: null,
  as_of: "2026-11-08T02:00:00Z",
  summary: documentSummary,
};

export const submissionView = {
  environment_id: documentView.environment_id,
  organization_id: documentView.organization_id,
  submission_id: "50000000-0000-4000-8000-000000000001",
  doc_id: documentView.doc_id,
  doc_version: "2",
  snapshot_version: "1",
  title: "区域活动资料清单",
  category: "活动复盘",
  body: "# 区域活动资料清单\n\n## 范围\n\n广州区域门店的活动资料整理。",
  tags: ["活动", "资料"],
  source_name: "会员日活动复盘模板",
  source_version: "v2.0",
  source_locator: "活动资料范围",
  audience: "business",
  effective_from: "2026-11-01",
  effective_until: "2027-10-31",
  purpose: "供业务岗位复用活动资料清单",
  status: "pending" as const,
  submitted_by: "30000000-0000-4000-8000-000000000001",
  submitted_by_name: "李晓晴",
  department_label: "广东运营中心",
  submitted_at: "2026-11-08T02:00:00Z",
  reviewer_id: null,
  review_decision: null,
  review_reason: null,
  reviewed_at: null,
  published_doc_id: null,
  published_version: null,
  events: [
    {
      action: "提交知识",
      detail: "固定个人修订 r2，提交后正文保持不变",
      actor_id: "30000000-0000-4000-8000-000000000001",
      actor_name: "李晓晴",
      occurred_at: "2026-11-08T02:00:00Z",
    },
  ],
};

export const submissionPage = {
  items: [submissionView],
  next_cursor: null,
  as_of: "2026-11-08T02:00:00Z",
  total_count: "1",
  summary: {
    total: 1,
    draft: 0,
    pending: 1,
    returned: 0,
    published: 0,
    revoked: 0,
  },
};

export const importView = {
  import_id: "60000000-0000-4000-8000-000000000001",
  name: "门店运营手册",
  collection: "运营知识资料",
  source_type: "本地文件",
  source_ref: "DOC-OPS-202611-NEW",
  source_version: "v1.0",
  owner_label: "周敏",
  organization_scope: "广东运营中心",
  license: "企业内部使用",
  region: "华南一区",
  file_name: "门店运营手册.md",
  media_type: "text/markdown",
  status: "Ready",
  content: "# 门店运营手册\n\n责任人：周敏",
  matrix: [
    {
      field: "责任人",
      original_locator: "第 3 行",
      extracted_value: "周敏",
      reviewed_value: "周敏",
      basis: "原文一致",
    },
  ],
  created_at: "2026-11-08T02:00:00Z",
  updated_at: "2026-11-08T02:00:00Z",
};

export const parseTaskView = {
  task_id: "70000000-0000-4000-8000-000000000001",
  import_id: importView.import_id,
  status: "Ready" as const,
  progress: 100,
  parser: "Markdown 标题与文本段",
  result_ref: "urn:senly:knowledge:extraction:1",
  error_message: null,
  started_at: "2026-11-08T02:00:00Z",
  finished_at: "2026-11-08T02:00:00Z",
  created_at: "2026-11-08T02:00:00Z",
  fields: importView.matrix,
};

export const indexView = {
  doc_id: documentView.doc_id,
  doc_version: "2",
  state: "Ready" as const,
  manifest_id: "80000000-0000-4000-8000-000000000001",
  profile_version: "SIMULATED-index-v1",
  chunk_count: 2,
  error_message: null,
  built_at: "2026-11-08T02:00:00Z",
};

export const chunkPage = {
  items: [
    {
      chunk_id: "81000000-0000-4000-8000-000000000001",
      doc_id: documentView.doc_id,
      doc_version: "2",
      ordinal: 0,
      section_path: ["门店运营手册"],
      locator: { line_start: 1, line_end: 6 },
      text: "# 门店运营手册\n\n## 每日工作时间表\n\n责任人：周敏。",
      checksum: "a".repeat(64),
      parser_version: "markdown-v1",
      chunker_version: "knowledge-chunker-v1",
    },
  ],
  as_of: "2026-11-08T02:00:00Z",
};

export const versionPage = {
  items: [
    {
      doc_version: "2",
      title: documentView.title,
      status: "Published" as const,
      created_by: documentView.owner_id,
      created_at: "2026-11-08T02:00:00Z",
      reason: "审核通过",
    },
    {
      doc_version: "1",
      title: documentView.title,
      status: "Published" as const,
      created_by: documentView.owner_id,
      created_at: "2026-11-01T02:00:00Z",
      reason: "创建知识资料",
    },
  ],
  as_of: "2026-11-08T02:00:00Z",
};

export const referencePage = {
  items: [
    {
      reference_id: "82000000-0000-4000-8000-000000000001",
      submission_id: null,
      doc_id: documentView.doc_id,
      doc_version: "2",
      chunk_id: chunkPage.items[0].chunk_id,
      checksum: chunkPage.items[0].checksum,
      version: "2",
      quote: chunkPage.items[0].text,
      locator: "第 1–6 行",
      used_by: "编译产物 Wiki · 30000000-0000-4000-8000-000000000001",
      used_at: "2026-11-08T02:00:00Z",
      authorized: true,
    },
  ],
  as_of: "2026-11-08T02:00:00Z",
};

export const permissionView = {
  doc_id: documentView.doc_id,
  organization_scope: "广东运营中心",
  allowed_roles: "运营岗位，运营主管",
  owner_name: "李晓晴",
  doc_version: "2",
  valid_from: "2026-11-01T00:00:00Z",
  valid_until: "2027-10-31T00:00:00Z",
  license: "企业内部使用",
  source_file: "门店运营手册.md",
  search_enabled: true,
  download_enabled: true,
  acl_policy_ref: "83000000-0000-4000-8000-000000000001",
};

export const pipelineView = {
  pipeline_id: "84000000-0000-4000-8000-000000000001",
  doc_id: documentView.doc_id,
  doc_version: "2",
  config: {
    parser: "Markdown 标题与文本段",
    chunk_size: 650,
    chunk_overlap: 80,
    embedding_model: "MDL-EMBED-01 / 2026.09",
    rerank_model: "MDL-RERANK-01 / 2026.10-r2",
    metadata_mapping: "title, category, tags",
  },
  stages: [
    { stage: "解析", input_ref: "门店运营手册.md", status: "Ready", source: "v3.3" },
    { stage: "分段", input_ref: "r2", status: "Ready", source: "knowledge-chunker-v1" },
  ],
  created_at: "2026-11-08T02:00:00Z",
};

export const compilationView = {
  compilation_id: "85000000-0000-4000-8000-000000000001",
  doc_id: documentView.doc_id,
  doc_version: "2",
  format: "Wiki" as const,
  content: "# 门店运营手册\n\n## 每日工作时间表\n\n责任人：周敏。",
  checksum: "b".repeat(64),
  created_at: "2026-11-08T02:00:00Z",
};

export const compilationPage = {
  items: [compilationView],
  as_of: "2026-11-08T02:00:00Z",
};

export const conflictPage = {
  items: [
    {
      conflict_id: "86000000-0000-4000-8000-000000000001",
      doc_id: documentView.doc_id,
      base_version: "1",
      incoming_version: "1",
      published_version: "2",
      status: "Open" as const,
      resolution: null,
      reason: null,
      created_at: "2026-11-08T02:00:00Z",
      resolved_at: null,
    },
  ],
  as_of: "2026-11-08T02:00:00Z",
};

export function defaultHandler(request: RequestRecord): StubResponse {
  const url = request.url;
  if (url.includes("favorites=true") || url.includes("contributed=true")) {
    return {
      body: {
        items: [],
        next_cursor: null,
        as_of: "2026-11-08T02:00:00Z",
        summary: {
          total: 0,
          draft: 0,
          pending: 0,
          returned: 0,
          published: 0,
          revoked: 0,
        },
      },
    };
  }
  if (url.includes("/documents?") || url.endsWith("/documents")) {
    return { body: documentPage };
  }
  if (url.includes("/submissions?") || url.endsWith("/submissions")) {
    return { body: submissionPage };
  }
  if (url.includes("/review-queue/")) return { body: submissionView };
  if (url.includes("/review-queue")) return { body: submissionPage };
  if (url.includes("/submissions/")) return { body: submissionView };
  if (url.includes("/versions/")) return { body: documentView };
  if (url.includes("/versions")) return { body: versionPage };
  if (url.includes("/chunks")) return { body: chunkPage };
  if (url.includes("/index")) return { body: indexView };
  if (url.includes("/permissions")) return { body: permissionView };
  if (url.includes("/references")) return { body: referencePage };
  if (url.includes("/pipeline")) return { body: pipelineView };
  if (url.includes("/compilations")) return { body: compilationPage };
  if (url.includes("/compile")) return { status: 201, body: compilationView };
  if (url.includes("/imports/") && url.includes("/parse-tasks")) {
    return { body: { items: [parseTaskView], as_of: "2026-11-08T02:00:00Z" } };
  }
  if (url.includes("/imports/") && url.includes("/extraction")) return { body: importView };
  if (url.includes("/imports/") && url.includes("/document")) {
    return { status: 201, body: documentView };
  }
  if (url.includes("/imports/") && url.includes("/parse")) return { status: 202, body: parseTaskView };
  if (url.includes("/imports/")) return { body: importView };
  if (url.includes("/imports")) {
    return { body: { items: [importView], as_of: "2026-11-08T02:00:00Z" } };
  }
  if (url.includes("/conflicts/")) {
    return {
      body: {
        ...conflictPage.items[0],
        status: "DraftKept",
        resolution: "DraftKept",
        reason: "保留草稿",
        resolved_at: "2026-11-08T03:00:00Z",
      },
    };
  }
  if (url.includes("/conflicts")) return { body: conflictPage };
  if (url.includes("/favorites/")) return { body: documentView };
  if (url.includes("/favorites")) return { status: 201, body: documentView };
  if (url.includes("/documents/") && request.method === "PATCH") return { body: documentView };
  if (url.includes("/documents/")) return { body: documentView };
  return { status: 404, body: { message: "未登记测试响应" } };
}

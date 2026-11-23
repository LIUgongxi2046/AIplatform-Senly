import React, { type ComponentType } from "react";
import { createServer, type ServerResponse } from "node:http";
import type { TestContext } from "node:test";
import { JSDOM } from "jsdom";
import { MemoryRouter } from "react-router";
import {
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type { ViewContext } from "../../apps/web/src/app/context";
import type {
  Citation,
  ConversationMessage,
  ConversationThread,
  Handoff,
  Retrieval,
  TurnResult,
} from "../../apps/web/src/features/chat/api";
import { ApiClient } from "../../apps/web/src/lib/api";

export const ids = {
  principal: "00000000-0000-4000-8000-000000000001",
  organization: "00000000-0000-4000-8000-000000000002",
  environment: "00000000-0000-4000-8000-000000000003",
  thread: "00000000-0000-4000-8000-000000000004",
  retrieval: "00000000-0000-4000-8000-000000000005",
  message: "00000000-0000-4000-8000-000000000006",
  reference: "00000000-0000-4000-8000-000000000007",
  document: "00000000-0000-4000-8000-000000000008",
  chunk: "00000000-0000-4000-8000-000000000009",
  receiver: "00000000-0000-4000-8000-000000000010",
  handoff: "00000000-0000-4000-8000-000000000011",
} as const;

export interface RecordedRequest {
  method: string;
  path: string;
  search: string;
  body: string;
}

export type Handler = (
  request: RecordedRequest,
  response: ServerResponse,
) => void | Promise<void>;

const now = "2026-11-17T10:00:00Z";

export function thread(
  changes: Partial<ConversationThread> = {},
): ConversationThread {
  return {
    environment_id: ids.environment,
    organization_id: ids.organization,
    thread_id: ids.thread,
    principal_id: ids.principal,
    title: "门店制度查询",
    capability: "知识查询",
    application_version: "v1",
    status: "Active",
    message_count: 2,
    current_retrieval_id: ids.retrieval,
    created_at: now,
    updated_at: now,
    version: "2",
    ...changes,
  };
}

export function citation(changes: Partial<Citation> = {}): Citation {
  return {
    reference_id: ids.reference,
    doc_id: ids.document,
    doc_version: "2",
    chunk_id: ids.chunk,
    title: "门店运营手册",
    section_path: ["第三章 · 经营日报"],
    locator: { line_start: 12, line_end: 14 },
    excerpt: "次日经营日报由运营主管复核，异常事项应明确责任人与处理期限。",
    source_ref: `urn:senly:knowledge:document:${ids.document}:v2#chunk:${ids.chunk}`,
    score: 0.42,
    locator_label: "第三章 · 经营日报 · 第 12—14 行",
    ...changes,
  };
}

export function message(
  role: "User" | "Assistant",
  changes: Partial<ConversationMessage> = {},
): ConversationMessage {
  return {
    environment_id: ids.environment,
    organization_id: ids.organization,
    thread_id: ids.thread,
    message_id:
      role === "User"
        ? "00000000-0000-4000-8000-000000000012"
        : ids.message,
    ordinal: role === "User" ? 0 : 1,
    role,
    text:
      role === "User"
        ? "门店经营日报需要由谁复核？"
        : "根据当前授权范围内已发布的资料：\n次日经营日报由运营主管复核。",
    status: role === "User" ? "Completed" : "Completed",
    retrieval_id: role === "User" ? null : ids.retrieval,
    citations: role === "User" ? [] : [citation()],
    verified: role === "Assistant",
    created_at: now,
    version: "1",
    ...changes,
  };
}

export function retrieval(changes: Partial<Retrieval> = {}): Retrieval {
  return {
    environment_id: ids.environment,
    organization_id: ids.organization,
    retrieval_id: ids.retrieval,
    thread_id: ids.thread,
    principal_id: ids.principal,
    question: "门店经营日报需要由谁复核？",
    status: "Completed",
    answer: "根据当前授权范围内已发布的资料：次日经营日报由运营主管复核。",
    evidence_sufficient: true,
    top_k: 5,
    document_id: ids.document,
    requested_version: "2",
    profile_version: "knowledge-lexical-v1",
    citations: [citation()],
    results: [
      {
        reference_id: ids.reference,
        doc_id: ids.document,
        doc_version: "2",
        chunk_id: ids.chunk,
        title: "门店运营手册",
        excerpt: "次日经营日报由运营主管复核，异常事项应明确责任人与处理期限。",
        section_path: ["第三章 · 经营日报"],
        locator: { line_start: 12, line_end: 14 },
        locator_label: "第三章 · 经营日报 · 第 12—14 行",
        score: 0.42,
      },
    ],
    steps: [
      {
        name: "问题归一化",
        status: "completed",
        detail: "提取 4 个检索词项",
        at: now,
      },
      {
        name: "授权范围过滤",
        status: "completed",
        detail: "当前授权范围内有 1 份有效已发布资料",
        at: now,
      },
      {
        name: "词法召回与排序",
        status: "completed",
        detail: "从 1 个分段中命中 1 个，保留 1 个",
        at: now,
      },
      {
        name: "引用复核",
        status: "completed",
        detail: "引用版本、分段摘要与当前发布版本一致",
        at: now,
      },
      {
        name: "有依据回答",
        status: "completed",
        detail: "按引用片段生成回答，停止生成无来源结论",
        at: now,
      },
    ],
    created_at: now,
    completed_at: now,
    version: "1",
    ...changes,
  };
}

export function turnResult(
  changes: Partial<TurnResult> = {},
): TurnResult {
  return {
    thread: thread(),
    user_message: message("User"),
    assistant_message: message("Assistant"),
    retrieval: retrieval(),
    ...changes,
  };
}

export function handoff(changes: Partial<Handoff> = {}): Handoff {
  return {
    environment_id: ids.environment,
    organization_id: ids.organization,
    handoff_id: ids.handoff,
    thread_id: ids.thread,
    retrieval_id: ids.retrieval,
    sender_id: ids.principal,
    receiver_id: ids.receiver,
    receiver_name: "模拟接收岗位",
    receiver_role: "内容负责人",
    reason: "需要内容负责人复核资料版本",
    deadline_at: "2026-11-18T10:00:00Z",
    status: "AwaitingReceipt",
    accepted_at: null,
    returned_at: null,
    decision_reason: null,
    created_at: now,
    updated_at: now,
    version: "1",
    ...changes,
  };
}

export async function startChatServer(t: TestContext, handler: Handler) {
  const requests: RecordedRequest[] = [];
  const server = createServer((request, response) => {
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer) => chunks.push(chunk));
    request.on("end", () => {
      const recorded: RecordedRequest = {
        method: request.method ?? "GET",
        path: new URL(request.url ?? "/", "http://localhost").pathname,
        search: new URL(request.url ?? "/", "http://localhost").search,
        body: Buffer.concat(chunks).toString(),
      };
      requests.push(recorded);
      void Promise.resolve(handler(recorded, response)).catch((error) => {
        response.writeHead(500, { "Content-Type": "application/json" });
        response.end(
          JSON.stringify({
            code: "SIMULATED_HANDLER_FAILURE",
            request_id: ids.principal,
            message: error instanceof Error ? error.message : "处理失败",
            recovery_action: "READ_CURRENT",
            retryable: false,
            related_refs: [],
          }),
        );
      });
    });
  });
  await new Promise<void>((resolve) =>
    server.listen(0, "127.0.0.1", resolve),
  );
  const address = server.address();
  if (!address || typeof address === "string")
    throw new Error("测试服务没有取得监听地址");
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  return {
    origin: `http://127.0.0.1:${address.port}`,
    requests,
  };
}

export function respond(
  response: ServerResponse,
  status: number,
  value: unknown,
) {
  const body = JSON.stringify(value);
  response.writeHead(status, {
    "Content-Type": "application/json",
    "Content-Length": Buffer.byteLength(body),
  });
  response.end(body);
}

export function errorBody(code: string, message: string) {
  return {
    code,
    request_id: ids.principal,
    message,
    recovery_action: "READ_CURRENT",
    retryable: false,
    related_refs: [],
  };
}

export async function renderChatPage(
  t: TestContext,
  Page: ComponentType<ScreenProps>,
  screenId: keyof typeof ids | string,
  params: URLSearchParams,
  origin: string,
) {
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
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });
  const context: ViewContext = {
    principal_id: ids.principal,
    environment_id: ids.environment,
    organization_id: ids.organization,
    policy_version: "1",
    screen_id: screenId,
    object_id: params.get("thread") ?? params.get("reference"),
    object_version: null,
    session_id: null,
    request_epoch: 1,
  };
  const api = new ApiClient(() => "SIMULATED-csrf");
  const view = testing.render(
    <React.Fragment>
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[`/${screenId}?${params.toString()}`]}>
          <Page
            api={api}
            context={context}
            params={params}
            workbench={screenId.startsWith("K") ? "developer" : "employee"}
          />
        </MemoryRouter>
      </QueryClientProvider>
    </React.Fragment>,
  );
  t.after(() => {
    testing.cleanup();
    client.clear();
    globalThis.fetch = originalFetch;
    dom.window.close();
  });
  return {
    ...view,
    view,
    fireEvent: testing.fireEvent,
    waitFor: testing.waitFor,
    act: testing.act,
    client,
  };
}

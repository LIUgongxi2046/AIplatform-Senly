import React from "react";
import { JSDOM } from "jsdom";
import { afterEach } from "node:test";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";
import { ApiClient } from "../../apps/web/src/lib/api";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import type {
  AttemptView,
  CoursePage,
  CourseView,
  EnrollmentView,
  ExamView,
} from "../../apps/web/src/features/training/api";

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
export const COURSE_ID = "44444444-4444-4444-8444-444444444444";
export const ATTEMPT_ID = "55555555-5555-4555-8555-555555555555";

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
    screen_id: "O01",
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
  initialEntry = "/O01",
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

export function coursePage(changes: Partial<CoursePage> = {}): CoursePage {
  return {
    items: [
      {
        course_id: COURSE_ID,
        course_number: "TRN-OPS-001",
        title: "门店开闭店操作",
        position: "门店运营",
        chapter_count: 2,
        syllabus_version: "v2.1",
        status: "Published",
        status_label: "已发布",
        enrollment_state: null,
        enrollment_label: null,
        progress: null,
        can_learn: true,
        can_exam: true,
      },
      {
        course_id: "44444444-4444-4444-8444-444444444445",
        course_number: "TRN-OPS-002",
        title: "商品陈列规范",
        position: "门店运营",
        chapter_count: 3,
        syllabus_version: "v1.8",
        status: "Published",
        status_label: "已发布",
        enrollment_state: "Learning",
        enrollment_label: "学习中",
        progress: 40,
        can_learn: true,
        can_exam: true,
      },
    ],
    next_cursor: null,
    total: 2,
    as_of: "2026-11-17T10:00:00Z",
    ...changes,
  };
}

export function enrollmentView(
  changes: Partial<EnrollmentView> = {},
): EnrollmentView {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    enrollment_id: "66666666-6666-4666-8666-666666666666",
    course_id: COURSE_ID,
    principal_id: PRINCIPAL,
    position: "门店运营",
    progress: 50,
    state: "Learning",
    state_label: "学习中",
    completed_chapters: [0],
    version: "1",
    updated_at: "2026-11-17T10:00:00Z",
    ...changes,
  };
}

export function courseView(changes: Partial<CourseView> = {}): CourseView {
  return {
    course_id: COURSE_ID,
    course_number: "TRN-OPS-001",
    title: "门店开闭店操作",
    position: "门店运营",
    syllabus_version: "v2.1",
    status: "Published",
    status_label: "已发布",
    chapters: [
      {
        index: 0,
        title: "开店与闭店操作",
        content: "本章说明门店每日开店检查、设备开启与闭店清场的标准动作。",
        completed: true,
      },
      {
        index: 1,
        title: "营业数据核对",
        content: "本章说明营业数据核对步骤，包括订单、收款与交接账目。",
        completed: false,
      },
    ],
    enrollment: enrollmentView(),
    can_learn: true,
    can_exam: true,
    ...changes,
  };
}

export function examView(changes: Partial<ExamView> = {}): ExamView {
  return {
    course_id: COURSE_ID,
    course_number: "TRN-OPS-001",
    title: "门店开闭店操作",
    question_bank_version: "v2.1",
    questions: [
      {
        index: 0,
        question: "闭店前必须完成的核对动作是",
        options: ["营业数据核对", "直接锁门", "无需核对", "仅关闭照明"],
      },
      {
        index: 1,
        question: "营业数据核对的责任人是",
        options: ["门店负责人", "任意访客", "无需复核", "外部供应商"],
      },
    ],
    can_submit: true,
    ...changes,
  };
}

export function attemptView(changes: Partial<AttemptView> = {}): AttemptView {
  return {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    attempt_id: ATTEMPT_ID,
    attempt_number: "EXAM-00001",
    course_id: COURSE_ID,
    principal_id: PRINCIPAL,
    question_bank_version: "v2.1",
    score: 100,
    pass_score: 60,
    passed: true,
    state: "Scored",
    state_label: "已评分",
    score_basis: [
      {
        question_index: 0,
        question: "闭店前必须完成的核对动作是",
        your_answer: "营业数据核对",
        correct_answer: "营业数据核对",
        correct: true,
      },
      {
        question_index: 1,
        question: "营业数据核对的责任人是",
        your_answer: "门店负责人",
        correct_answer: "门店负责人",
        correct: true,
      },
    ],
    retraining_requirement: null,
    version: "1",
    submitted_at: "2026-11-17T10:00:00Z",
    ...changes,
  };
}

import { useEffect, useState } from "react";
import type { DependencyList, ReactNode } from "react";
import Markdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import type { FieldEntry, ScreenDefinition } from "../../components/screen";
import type { DocumentStatus, SubmissionStatus } from "./api";

export type Loadable<T> =
  | { status: "loading" }
  | { status: "ready"; data: T }
  | { status: "error"; error: unknown };

export function useLoad<T>(
  load: (signal: AbortSignal) => Promise<T>,
  dependencies: DependencyList,
): Loadable<T> {
  const [state, setState] = useState<Loadable<T>>({ status: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading" });
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ status: "ready", data });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setState({ status: "error", error });
      },
    );
    return () => controller.abort();
    // 加载函数由依赖列表显式控制。
  }, dependencies);
  return state;
}

export function openScreen(
  screen_id: string,
  parameters: Record<string, string | null | undefined> = {},
) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(parameters))
    if (value !== null && value !== undefined) search.set(key, value);
  window.location.hash = `#${screen_id}${search.size > 0 ? "?" + search.toString() : ""}`;
}

export function newKey(prefix: string): string {
  return `${prefix}-${globalThis.crypto.randomUUID()}`;
}

export function formatMoment(value: string | null | undefined): string {
  if (!value) return "未记录";
  return new Date(value).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour12: false,
  });
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "未配置";
  return value.slice(0, 10);
}

export const documentStatusLabels: Record<DocumentStatus, string> = {
  Draft: "个人草稿",
  Submitted: "审核中",
  Approved: "已通过",
  Indexing: "建立索引",
  Published: "已发布",
  Rejected: "退回修改",
  Revoked: "已停用",
  Deleted: "已删除",
  Failed: "处理失败",
};

export const submissionStatusLabels: Record<SubmissionStatus, string> = {
  pending: "审核中",
  approved: "已入库",
  returned: "退回修改",
  withdrawn: "已撤回",
};

export function documentStatusLabel(status: DocumentStatus): string {
  return documentStatusLabels[status] ?? status;
}

export function submissionStatusLabel(status: SubmissionStatus): string {
  return submissionStatusLabels[status] ?? status;
}

export function documentFields(view: {
  doc_id: string;
  title: string;
  category: string;
  owner_name: string;
  doc_version: string;
  published_version: string | null;
  status: DocumentStatus;
  department_label: string;
  classification: string;
  valid_from: string | null;
  valid_until: string | null;
  source_name: string;
  source_version: string;
  source_locator: string;
  allowed_roles: string;
  license: string;
  updated_at: string;
}): FieldEntry[] {
  return [
    { name: "文档编号", value: view.doc_id },
    { name: "资料名称", value: view.title },
    { name: "主题分类", value: view.category },
    { name: "资料责任人", value: view.owner_name },
    { name: "当前版本", value: `r${view.doc_version}` },
    { name: "发布版本", value: view.published_version ? `r${view.published_version}` : "尚未发布" },
    { name: "当前状态", value: documentStatusLabel(view.status) },
    { name: "归属部门", value: view.department_label },
    { name: "保密等级", value: view.classification },
    { name: "生效日期", value: formatDate(view.valid_from) },
    { name: "有效期限", value: formatDate(view.valid_until) },
    { name: "来源文件", value: view.source_name },
    { name: "来源版本", value: view.source_version },
    { name: "原文位置", value: view.source_locator },
    { name: "允许的岗位", value: view.allowed_roles },
    { name: "使用许可", value: view.license },
    { name: "更新时间", value: formatMoment(view.updated_at) },
  ];
}

export function MarkdownBody({ body }: { body: string }) {
  return (
    <article className="markdown-prose">
      <Markdown rehypePlugins={[rehypeSanitize]}>{body}</Markdown>
    </article>
  );
}

export function K7({ children }: { children: ReactNode }) {
  return (
    <div className="k7" data-knowledge-v7>
      {children}
    </div>
  );
}

export function AccessBand({
  icon,
  title,
  detail,
  pill,
}: {
  icon: ReactNode;
  title: string;
  detail: string;
  pill: ReactNode;
}) {
  return (
    <div className="k7-access-band">
      {icon}
      <span>
        <strong>{title}</strong>
        <small>{detail}</small>
      </span>
      {pill}
    </div>
  );
}

export function screenDefinition(
  values: Omit<ScreenDefinition, "fields" | "sections"> & {
    sections?: ScreenDefinition["sections"];
  },
): ScreenDefinition {
  return {
    fields: [],
    sections: [],
    ...values,
  };
}

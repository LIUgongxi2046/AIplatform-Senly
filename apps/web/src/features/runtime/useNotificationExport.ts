import { useEffect, useRef, useState } from "react";
import Papa from "papaparse";
import type { GovernanceExportResult } from "@senly/contracts/governance";
import type {
  NotificationExportContent,
  NotificationExportFilter,
  NotificationExportInput,
  NotificationMessageView,
} from "@senly/contracts/personal";
import { contextStore, type ViewContext } from "../../app/context";
import { ApiError, type ApiClient } from "../../lib/api";
import { checked, validator } from "../../lib/schema";
import { formatMoment } from "./common";

const personal = "urn:senly:lld:personal:1.0.0";
const validateKey = validator<string>(personal, "NotificationExportRequestKey");
const validateId = validator<string>(personal, "PersonalId");
const validateInput = validator<NotificationExportInput>(
  personal,
  "NotificationExportInput",
);
const validateContent = validator<NotificationExportContent>(
  personal,
  "NotificationExportContent",
);
const validateResult = validator<GovernanceExportResult>(
  "urn:senly:lld:governance:1.0.0",
  "GovernanceExportResult",
);
const path = "/api/v1/notifications/export";
const storagePrefix = "senly.notification-export:";
export const notificationColumns = [
  "通知内容",
  "关联对象",
  "时间",
  "接收人",
  "状态",
];

class NotificationPageChanged extends Error {}

export function notificationCells(item: NotificationMessageView) {
  return [
    item.title,
    item.source_resource_id,
    formatMoment(item.source_occurred_at),
    item.receiver_id,
    item.read_state === "READ" ? "已读" : "未读",
  ];
}

interface ExportRequest {
  key: string;
  input: NotificationExportInput;
  ids: string[];
  submit: boolean;
}

function readRequest(storageKey: string): ExportRequest | null {
  const saved = window.sessionStorage.getItem(storageKey);
  if (saved === null) return null;
  const value: unknown = JSON.parse(saved);
  if (value === null || typeof value !== "object" || Array.isArray(value))
    throw new Error("原通知导出请求格式无效");
  const entry = value as Record<string, unknown>;
  if (!Array.isArray(entry.ids) || typeof entry.submit !== "boolean")
    throw new Error("原通知导出请求状态无效");
  const ids = entry.ids.map((id: unknown) => checked(validateId, id));
  if (new Set(ids).size !== ids.length) throw new Error("原通知页面含重复记录");
  return {
    key: checked(validateKey, entry.key),
    input: checked(validateInput, entry.input),
    ids,
    submit: entry.submit,
  };
}

function downloadPage(
  content: NotificationExportContent,
  result: GovernanceExportResult,
  request: ExportRequest,
  context: ViewContext,
) {
  if (
    content.environment_id !== context.environment_id ||
    content.organization_id !== context.organization_id ||
    content.principal_id !== context.principal_id ||
    content.scope_id !== context.scope_id ||
    content.scope_version !== context.scope_version ||
    content.purpose !== context.purpose ||
    content.export_id !== result.export_id ||
    content.snapshot_id !== result.scope_snapshot_ref ||
    content.run_id !== result.run_id ||
    content.job_id !== result.job_id ||
    (["channel", "delivery_status", "read_state", "search"] as const).some(
      (field) => content.filters[field] !== request.input.filters[field],
    )
  )
    throw new Error("通知导出结果与原请求或当前范围不一致");
  const documents = new Map<string, NotificationMessageView>();
  for (const { notification_id, version, document } of content.items) {
    if (
      notification_id !== document.resource_id ||
      version !== document.version ||
      document.environment_id !== context.environment_id ||
      document.organization_id !== context.organization_id ||
      document.receiver_id !== context.principal_id ||
      documents.has(notification_id)
    )
      throw new Error("通知导出记录与当前范围不一致");
    documents.set(notification_id, document);
  }
  const csv = Papa.unparse(
    {
      fields: notificationColumns,
      data: request.ids.map((id) => {
        const item = documents.get(id);
        if (!item)
          throw new NotificationPageChanged("原页面通知已变化，请重新读取通知");
        return notificationCells(item);
      }),
    },
    { quotes: true, newline: "\r\n", escapeFormulae: true },
  );
  const url = URL.createObjectURL(
    new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }),
  );
  const anchor = document.createElement("a");
  anchor.href = url;
  const date = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
  }).format(new Date(content.as_of));
  anchor.download = `通知中心-${date.replaceAll("-", "")}.csv`;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function useNotificationExport(api: ApiClient, context: ViewContext) {
  const controller = useRef<AbortController | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState<unknown>(null);
  const storageKey =
    storagePrefix +
    JSON.stringify([
      context.principal_id,
      context.environment_id,
      context.organization_id,
      context.scope_id,
      context.scope_version,
      context.policy_version,
      context.purpose,
    ]);
  useEffect(() => {
    setMessage("");
    setError(null);
    const storage = window.sessionStorage;
    for (const key of Object.keys(storage)) {
      if (key.startsWith(storagePrefix) && key !== storageKey)
        storage.removeItem(key);
    }
    const unregister = contextStore.registerCleanup(() => {
      controller.current?.abort();
      storage.removeItem(storageKey);
    });
    return () => {
      unregister();
      controller.current?.abort();
      controller.current = null;
    };
  }, [api, context.request_epoch, storageKey]);

  const start = (filters: NotificationExportFilter, ids: string[]) => {
    if (controller.current !== null) return;
    const storage = window.sessionStorage;
    const active = new AbortController();
    controller.current = active;
    const signal = AbortSignal.any([
      active.signal,
      AbortSignal.timeout(60_000),
    ]);
    setMessage("正在导出通知");
    setError(null);
    let original: ExportRequest | null = null;
    let lookingUp = false;
    const perform = async () => {
      if (!context.scope_id || !context.scope_version || !context.purpose)
        throw new Error("当前会话缺少通知导出范围");
      original = readRequest(storageKey) ?? {
        key: crypto.randomUUID(),
        input: checked(validateInput, {
          filters,
          purpose: context.purpose,
          expected_scope_version: context.scope_version,
        }),
        ids,
        submit: true,
      };
      const request = original;
      const submit = request.submit;
      storage.setItem(
        storageKey,
        JSON.stringify({ ...request, submit: false }),
      );
      lookingUp = !submit;
      let result = submit
        ? await api.write(
            path,
            request.input,
            request.key,
            validateResult,
            signal,
          )
        : await api.read(
            `${path}?${new URLSearchParams({ request_key: request.key })}`,
            validateResult,
            signal,
          );
      lookingUp = false;
      for (
        let attempt = 0;
        result.state === "Pending" && attempt < 30;
        attempt += 1
      ) {
        await new Promise((resolve) => window.setTimeout(resolve, 1000));
        signal.throwIfAborted();
        result = await api.read(
          `${path}/${result.export_id}`,
          validateResult,
          signal,
        );
      }
      if (result.state === "Failed") {
        storage.removeItem(storageKey);
        if (result.error === null)
          throw new Error("通知导出失败记录缺少错误依据");
        throw new Error(result.error.message);
      }
      if (result.state !== "Ready")
        throw new Error("原通知导出待核查，请再次点击导出查询");
      const content = await api.read(
        `${path}/${result.export_id}/content`,
        validateContent,
        signal,
      );
      signal.throwIfAborted();
      downloadPage(content, result, request, context);
      storage.removeItem(storageKey);
    };
    void perform().then(
      () => {
        if (controller.current !== active || signal.aborted) return;
        controller.current = null;
        setMessage("文件已导出");
      },
      (failure: unknown) => {
        if (controller.current !== active || active.signal.aborted) return;
        if (failure instanceof NotificationPageChanged) {
          storage.removeItem(storageKey);
        } else if (
          lookingUp &&
          failure instanceof ApiError &&
          failure.status === 404 &&
          original
        ) {
          storage.setItem(
            storageKey,
            JSON.stringify({ ...original, submit: true }),
          );
        }
        controller.current = null;
        setMessage("");
        setError(failure);
      },
    );
  };
  return { start, message, error };
}

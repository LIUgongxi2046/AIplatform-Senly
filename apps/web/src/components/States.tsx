import { createContext, useContext, type ReactNode } from "react";
import type { RunView } from "@senly/contracts";
import { ApiError, HttpResponseError } from "../lib/api";
import { useSectionHref } from "../app/section-route";
import { ScreenLink } from "./screen/ScreenLink";
import type { ErrorEnvelope } from "@senly/contracts";

const recoveryText: Record<ErrorEnvelope["recovery_action"], string> = {
  REAUTHENTICATE: "请重新登录后继续。",
  READ_CURRENT: "请重新读取当前记录。",
  REVISE_INPUT: "请检查输入内容后再提交。",
  REQUEST_ACCESS: "请确认当前岗位，或联系负责人申请访问权限。",
  RECONCILE_ORIGINAL: "请查看原业务记录，核对处理结果。",
  CONTACT_OWNER: "请联系负责人，并提供下方的请求编号。",
  RESUME_STREAM: "请通过当前记录恢复连接并查看最新进度。",
};

export const RecoveryDestination = createContext<{ id: string; label: string } | null>(null);

export function SelectedRecordStatus({ list, detail, selected, emptyText }: {
  list: { isLoading: boolean; error: unknown; refetch: () => unknown };
  detail: { isLoading: boolean; error: unknown; refetch: () => unknown };
  selected: string | null;
  emptyText: string;
}) {
  if (detail.error) return <ErrorPanel error={detail.error} onRead={detail.refetch} />;
  if (list.error) return <ErrorPanel error={list.error} onRead={list.refetch} />;
  if (detail.isLoading || (!selected && list.isLoading)) return <StatusPanel state="loading" />;
  if (!selected) return <StatusPanel state="empty"><p>{emptyText}</p></StatusPanel>;
  return null;
}

export function StatusPanel({
  state,
  children,
  title,
}: {
  state:
    | "loading"
    | "empty"
    | "error"
    | "denied"
    | "waiting"
    | "selection"
    | "cancelled"
    | "recovering";
  children?: ReactNode;
  title?: string | undefined;
}) {
  const labels = {
    loading: "正在读取",
    empty: "当前范围没有记录",
    error: "读取失败",
    denied: "当前没有访问权限",
    waiting: "等待处理",
    selection: "请选择业务记录",
    cancelled: "任务已经取消",
    recovering: "正在恢复当前记录",
  };
  return (
    <section
      className={`status-panel ${state}`}
      role={state === "error" || state === "denied" ? "alert" : "status"}
      aria-busy={state === "loading" || state === "recovering" ? true : undefined}
    >
      <p className="status-title">{(state === "loading" || state === "recovering") &&
        <span className="status-spinner" aria-hidden="true" />}{title ?? labels[state]}</p>
      {children}
    </section>
  );
}

export function ErrorPanel({ error, onRead, operation, title }: {
  error: unknown;
  onRead?: () => void;
  operation?: "write";
  title?: string;
}) {
  const destination = useContext(RecoveryDestination);
  const scopedHref = useSectionHref();
  const returnLink = destination && <ScreenLink className="text-button" href={scopedHref(`#/${destination.id}`)}>返回{destination.label}</ScreenLink>;
  if (error instanceof ApiError) {
    const canRead = error.method === "GET" && error.status !== 401 && error.status !== 403 &&
      (error.envelope.recovery_action === "READ_CURRENT" || error.status >= 500);
    return (
      <StatusPanel state={error.status === 403 ? "denied" : "error"}
        title={title ?? (error.status !== 403 && error.method !== "GET" ? "操作未完成" : undefined)}>
        <p>{error.envelope.message}</p>
        <p>{error.status === 404 && error.envelope.recovery_action === "REAUTHENTICATE"
          ? "请返回上级页面，选择当前可以访问的记录。"
          : error.status === 403 && ["READ_CURRENT", "REAUTHENTICATE"].includes(error.envelope.recovery_action)
            ? recoveryText.REQUEST_ACCESS : recoveryText[error.envelope.recovery_action]}</p>
        <details className="status-details"><summary>错误详情</summary>
          <p>请求编号 <code>{error.envelope.request_id}</code></p>
          <p>错误代码 <code>{error.envelope.code}</code></p>
        </details>
        <div className="status-actions">
          {canRead && onRead && <button className="button" type="button" onClick={onRead}>重新读取</button>}
          {canRead && !onRead && destination && <button className="button" type="button" onClick={() => window.location.reload()}>重新打开当前页</button>}
          {error.status === 401 && <a href="/api/v1/auth/login">重新认证</a>}
          {returnLink}
        </div>
      </StatusPanel>
    );
  }
  const networkFailure = error instanceof TypeError && /fetch|network|load failed/i.test(error.message);
  const writing = operation === "write" || (error instanceof HttpResponseError && error.method !== "GET");
  const reopen = !writing && (networkFailure || (error instanceof HttpResponseError && error.status >= 500));
  return (
    <StatusPanel state="error" title={title ?? (writing ? "操作未完成" : undefined)}>
      <p>{networkFailure ? "无法连接服务，请检查网络连接。" : error instanceof Error ? error.message : "发生未知错误"}</p>
      {writing && (networkFailure || error instanceof HttpResponseError) && <p>请在连接恢复后查看原记录，确认提交结果。</p>}
      <div className="status-actions">
        {onRead && <button className="button" type="button" onClick={onRead}>重新读取</button>}
        {!onRead && reopen && destination && <button className="button" type="button" onClick={() => window.location.reload()}>重新打开当前页</button>}
        {returnLink}
      </div>
    </StatusPanel>
  );
}

export function FourStatePanel({ run }: { run: RunView }) {
  return (
    <dl className="four-states">
      <div>
        <dt>运行状态</dt>
        <dd>{run.execution_state}</dd>
      </div>
      <div>
        <dt>业务状态</dt>
        <dd>
          {run.business_state.authority === "NOT_APPLICABLE"
            ? run.business_state.not_applicable_reason
            : (run.business_state.state ?? "尚未取得")}
        </dd>
      </div>
      <div>
        <dt>计量状态</dt>
        <dd>{run.metering_state}</dd>
      </div>
      <div>
        <dt>审计状态</dt>
        <dd>{run.audit_state}</dd>
      </div>
    </dl>
  );
}

import type { ReactNode } from "react";
import type { RunView } from "@senly/contracts";
import { ApiError } from "../lib/api";

export function StatusPanel({
  state,
  children,
}: {
  state:
    | "loading"
    | "empty"
    | "error"
    | "denied"
    | "waiting"
    | "cancelled"
    | "recovering";
  children?: ReactNode;
}) {
  const labels = {
    loading: "正在读取",
    empty: "当前范围没有记录",
    error: "读取失败",
    denied: "当前没有访问权限",
    waiting: "等待处理",
    cancelled: "任务已经取消",
    recovering: "正在恢复当前记录",
  };
  return (
    <section
      className={`status-panel ${state}`}
      role={state === "error" || state === "denied" ? "alert" : "status"}
      aria-live="polite"
    >
      <p>{labels[state]}</p>
      {children}
    </section>
  );
}

export function ErrorPanel({ error }: { error: unknown }) {
  if (error instanceof ApiError)
    return (
      <StatusPanel state={error.status === 403 ? "denied" : "error"}>
        <p>{error.envelope.message}</p>
        <p>请求编号 {error.envelope.request_id}</p>
        <p>处理方式 {error.envelope.recovery_action}</p>
        {error.status === 401 && <a href="/api/v1/auth/login">重新认证</a>}
      </StatusPanel>
    );
  return (
    <StatusPanel state="error">
      <p>{error instanceof Error ? error.message : "发生未知错误"}</p>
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

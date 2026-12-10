import { useEffect, useState } from "react";
import type { DependencyList } from "react";
import type { RunView } from "@senly/contracts";
import type { FieldEntry } from "../../components/screen";
import { ActionLink, Pill } from "../../components/screen";
import { organizationName, type ViewContext } from "../../app/context";

export type Loadable<T> =
  | { status: "loading" }
  | { status: "ready"; data: T }
  | { status: "error"; error: unknown; reload: () => void };

export function useLoad<T>(
  load: (signal: AbortSignal) => Promise<T>,
  dependencies: DependencyList,
  nextRead?: (data: T) => number | false,
): Loadable<T> {
  const [state, setState] = useState<Loadable<T>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    setState({ status: "loading" });
    const read = () => {
      void load(controller.signal).then(
        (data) => {
          if (controller.signal.aborted) return;
          setState({ status: "ready", data });
          const delay = nextRead?.(data);
          if (typeof delay === "number") timer = setTimeout(read, delay);
        },
        (error: unknown) => {
          if (!controller.signal.aborted)
            setState({ status: "error", error, reload: () => setAttempt(value => value + 1) });
        },
      );
    };
    read();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
    // 加载函数由依赖列表显式控制。
  }, [...dependencies, attempt]);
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

export function formatMoment(value: string | null): string {
  if (value === null) return "未记录";
  return new Date(value).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour12: false,
  });
}

export function runFields(run: RunView): FieldEntry[] {
  return [
    { name: "任务编号", value: run.run_id },
    { name: "运行状态", value: run.execution_state },
    { name: "业务状态", value: run.business_state.state ?? run.business_state.authority },
    { name: "计量状态", value: run.metering_state },
    { name: "审计状态", value: run.audit_state },
    { name: "任务版本", value: run.version },
    { name: "应用版本标识", value: run.manifest_id },
    { name: "开始时间", value: formatMoment(run.created_at) },
    { name: "处理期限", value: formatMoment(run.deadline_at) },
  ];
}

export function contextFields(context: ViewContext): FieldEntry[] {
  return [
    { name: "当前员工", value: context.principal_id },
    { name: "授权组织", value: organizationName(context) },
    { name: "授权环境", value: context.environment_id },
  ];
}

export function stateLabel(state: string): string {
  return (
    {
      Created: "已创建",
      Ready: "已就绪",
      Waiting: "等待中",
      Running: "运行中",
      WaitingHuman: "等待人工处理",
      WaitingDevice: "等待设备",
      Unknown: "结果未知",
      Succeeded: "已完成",
      Failed: "执行失败",
      Rejected: "已拒绝",
      Expired: "已到期",
      Cancelled: "已取消",
    }[state] ?? state
  );
}

export function statusClass(state: string): string {
  return state === "Succeeded"
    ? "已完成"
    : state === "Failed"
      ? "失败"
      : state === "WaitingHuman"
        ? "等待人工"
        : stateLabel(state);
}

export function RunStateStrip({ run }: { run: RunView }) {
  return (
    <div className="state-strip" aria-label="任务四项状态">
      <Pill value={`执行：${stateLabel(run.execution_state)}`} />
      <Pill
        value={`业务：${run.business_state.state ?? (run.business_state.authority === "NOT_APPLICABLE" ? "不适用" : "尚未取得业务状态")}`}
      />
      <Pill value={`计量：${run.metering_state}`} />
      <Pill value={`审计：${run.audit_state}`} />
      <ActionLink
        href={`#R08?run=${run.run_id}`}
        label="核查状态"
        kind="text-button"
      />
    </div>
  );
}

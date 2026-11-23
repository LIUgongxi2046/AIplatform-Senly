import { listRuns, listSteps } from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ActionLink,
  StatusPanel,
  TraceScreen,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { formatMoment, openScreen, useLoad } from "./common";
import { screenDefinition } from "./screens-data";

const phaseState = {
  Ready: "pending",
  Running: "running",
  Waiting: "waiting",
  Succeeded: "completed",
  Failed: "failed",
  Skipped: "cancelled",
  Cancelled: "cancelled",
} as const;

export default function NodeRunRecordsPage({ api, params }: ScreenProps) {
  const screen = screenDefinition("F05");
  const runs = useLoad((signal) => listRuns(api, signal, { limit: 50 }), [api]);
  const requestedRun = params.get("run") ?? "";
  const firstRun = runs.status === "ready" ? runs.data.items[0]?.run_id ?? "" : "";
  const selected = requestedRun || firstRun;
  const steps = useLoad(
    (signal) => (selected ? listSteps(api, selected, signal) : Promise.resolve(null)),
    [api, selected],
  );

  if (runs.status === "loading" || steps.status === "loading")
    return <StatusPanel state="loading" />;
  if (runs.status === "error") return <ErrorPanel error={runs.error} />;
  if (steps.status === "error") return <ErrorPanel error={steps.error} />;
  if (runs.data.items.length === 0)
    return (
      <StatusPanel state="empty">
        <p>尚无运行记录。</p>
      </StatusPanel>
    );
  if (steps.data === null) return <ErrorPanel error={new Error("缺少运行编号")} />;

  return (
    <TraceScreen
      screen={screen}
      parent={{ id: "F02", label: "流程编排", href: "#F02" }}
      actions={
        <>
          <ActionLink href="#F02" label="打开编排" kind="button" />
          <ActionLink
            href={`#R09?run=${encodeURIComponent(selected)}`}
            label="查看运行输入输出"
            kind="button"
          />
        </>
      }
      phases={steps.data.items.map((step) => ({
        id: step.step_id,
        label: step.node_key,
        state: phaseState[step.status],
        ...(step.occurred_at ? { at: formatMoment(step.occurred_at) } : {}),
        description: `${step.queue} · 版本 ${step.version}`,
      }))}
      recordHref={`#R09?run=${encodeURIComponent(selected)}`}
      fields={[
        { name: "当前运行", value: selected },
        { name: "节点数量", value: String(steps.data.items.length) },
        {
          name: "运行来源",
          value: runs.data.items.find((item) => item.run_id === selected)?.manifest_id ?? "",
        },
        {
          name: "等待节点",
          value: String(steps.data.items.filter((item) => item.blockers.length > 0).length),
        },
      ]}
      onExport={() => openScreen("R09", { run: selected })}
    />
  );
}

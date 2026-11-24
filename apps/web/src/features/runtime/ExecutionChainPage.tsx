import { getSnapshot, listRunWaits, listSteps, listStepSpans } from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import { routeHref } from "../../app/routes";
import {
  ActionLink,
  Panel,
  StatusPanel,
  TraceScreen,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { StepEvidenceLinks } from "./StepEvidenceLinks";
import { formatMoment, openScreen, runFields, useLoad } from "./common";
import { screenDefinition } from "./screens-data";

const phaseStatus = {
  Ready: "pending",
  Running: "running",
  Waiting: "waiting",
  Succeeded: "completed",
  Failed: "failed",
  Skipped: "cancelled",
  Cancelled: "cancelled",
} as const;

export default function ExecutionChainPage({
  api,
  params,
  context,
}: ScreenProps) {
  const screen = screenDefinition("R05");
  const run_id = params.get("run") ?? context.object_id;
  const data = useLoad(
    (signal) =>
      run_id
        ? Promise.all([
            getSnapshot(api, run_id, signal),
            listSteps(api, run_id, signal),
            listRunWaits(api, run_id, signal),
            listStepSpans(api, run_id, signal),
          ])
        : Promise.resolve(null),
    [api, run_id, context.request_epoch],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  if (data.status === "ready" && data.data === null)
    return <ErrorPanel error={new Error("缺少任务编号")} />;
  const [snapshot, steps, waits, spans] = data.data!;
  const run = snapshot.run;
  if (
    run.run_id !== run_id ||
    run.environment_id !== context.environment_id ||
    run.organization_id !== context.organization_id ||
    spans.items.some(
      (item) =>
        item.run_id !== run_id ||
        !steps.items.some((step) => step.step_id === item.step_id),
    )
  )
    return <ErrorPanel error={new Error("节点链路与当前运行或范围不一致")} />;
  const pendingHuman = waits.items.find(
    (item) => item.kind === "HUMAN" && item.status === "Pending",
  );

  return (
    <>
      <TraceScreen
        screen={screen}
        parent={{ id: "R02", label: "任务详情", href: `#R02?run=${run_id}` }}
        actions={
          <>
            <ActionLink
              href={`#R09?run=${encodeURIComponent(run_id!)}`}
              label="技术运行详情"
              kind="button"
            />
            <ActionLink
              href={`#R02?run=${encodeURIComponent(run_id!)}`}
              label="返回任务详情"
              kind="button"
            />
          </>
        }
        phases={steps.items.map((step, index) => ({
          id: step.step_id,
          label: `${String(index + 1).padStart(2, "0")} ${step.node_key}`,
          state: phaseStatus[step.status],
          ...(step.occurred_at ? { at: formatMoment(step.occurred_at) } : {}),
          description: `${step.queue} · ${
            step.finished_at ? "已结束" : "尚未结束"
          }`,
          target: "R09",
        }))}
        recordHref={`#R09?run=${encodeURIComponent(run_id!)}`}
        fields={[
          ...runFields(run),
          { name: "步骤数量", value: String(steps.items.length) },
          { name: "等待数量", value: String(waits.items.length) },
          {
            name: "人工任务",
            value: pendingHuman?.question ?? "当前没有等待人工处理的节点",
          },
        ]}
        onExport={() => openScreen("R09", { run: run_id })}
      />
      <div className="section-space">
        <Panel title="节点详情">
          <ol className="obs-attempts">
            {steps.items.map((step) => {
              const source = new URLSearchParams(params);
              source.set("run", run.run_id);
              source.set("step", step.step_id);
              return (
                <li
                  key={step.step_id}
                  aria-current={
                    params.get("step") === step.step_id ? "true" : undefined
                  }
                >
                  <strong>{step.node_key}</strong>
                  <StepEvidenceLinks
                    run={run.run_id}
                    step={step.step_id}
                    spans={spans.items}
                    source={`#${routeHref("R05", source)}`}
                  />
                </li>
              );
            })}
          </ol>
        </Panel>
      </div>
    </>
  );
}

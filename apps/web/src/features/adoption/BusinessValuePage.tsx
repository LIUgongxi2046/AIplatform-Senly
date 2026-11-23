import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ChartBox,
  Facts,
  InsightRow,
  Metrics,
  Panel,
  StatusPanel,
  type ChartDraw,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { listAdoption, listValueRecords } from "./api";

function ratio(numerator: string | null, denominator: string | null): string {
  if (numerator === null || denominator === null) return "不可计算";
  const top = Number(numerator);
  const bottom = Number(denominator);
  if (bottom === 0) return "不可计算";
  return `${((top / bottom) * 100).toFixed(1)}%`;
}

const drawTasks: ChartDraw = (canvas, data) => {
  const values = (data ?? []) as number[];
  const context = canvas.getContext("2d");
  if (!context) return;
  const width = canvas.clientWidth || canvas.width;
  const height = canvas.clientHeight || canvas.height;
  context.clearRect(0, 0, width, height);
  const maximum = Math.max(1, ...values);
  const labels = ["全部业务任务", "AI 任务", "已采用任务"];
  const barWidth = Math.min(64, (width - 80) / labels.length - 24);
  values.forEach((value, index) => {
    const barHeight = (value / maximum) * (height - 48);
    const x = 40 + index * (barWidth + 24);
    context.fillStyle = "#63b98e";
    context.beginPath();
    context.roundRect(x, height - 28 - barHeight, barWidth, barHeight, 5);
    context.fill();
    context.fillStyle = "#18211E";
    context.font = "12px Inter, sans-serif";
    context.textAlign = "center";
    context.fillText(String(value), x + barWidth / 2, height - 34 - barHeight);
    context.fillText(labels[index] ?? "", x + barWidth / 2, height - 12);
  });
};

export function BusinessValuePage({ context, api }: ScreenProps) {
  const cohorts = useQuery({
    queryKey: resourceKey(context, "adoption-cohorts", { limit: 1 }),
    queryFn: ({ signal }) => listAdoption(api, { limit: 1 }, signal),
  });
  const current = cohorts.data?.items[0] ?? null;
  const values = useQuery({
    queryKey: resourceKey(context, "adoption-value-records", {
      task_cohort_id: current?.resource_id ?? null,
    }),
    queryFn: ({ signal }) =>
      listValueRecords(api, { task_cohort_id: current?.resource_id }, signal),
    enabled: current !== null,
  });
  if (cohorts.isPending || (current !== null && values.isPending))
    return <StatusPanel state="loading" />;
  if (cohorts.isError) return <ErrorPanel error={cohorts.error} />;
  if (values.isError) return <ErrorPanel error={values.error} />;
  if (current === null) return <StatusPanel state="empty" />;

  const summary = current.summary;
  const adopted = summary.adopted_original === null || summary.adopted_modified === null
    ? null
    : String(Number(summary.adopted_original) + Number(summary.adopted_modified));
  const valueRecord = values.data?.items[0] ?? null;
  const financeState = valueRecord?.calculation_state ?? null;

  return (
    <section aria-label="采用与价值">
      <div className="page-actions">
        <Link className="button primary" to="/B16">
          查看证据
        </Link>
      </div>
      <Metrics
        items={[
          { label: "业务任务总量", value: summary.all_tasks ?? "不可计算", icon: "list-todo" },
          { label: "AI 任务量", value: summary.entered_ai ?? "不可计算", icon: "zap" },
          { label: "采用数量", value: adopted ?? "不可计算", icon: "shield-check" },
          {
            label: "采用率",
            value: ratio(adopted, summary.entered_ai),
            icon: "chart-no-axes-combined",
          },
        ]}
      />
      <div className="grid-two section-space">
        <Panel title="任务数量">
          <ChartBox
            chartId="adoption-tasks"
            type="bar"
            ariaLabel="任务数量：全部业务任务、AI 任务、已采用任务"
            data={[
              Number(summary.all_tasks ?? 0),
              Number(summary.entered_ai ?? 0),
              Number(adopted ?? 0),
            ]}
            draw={drawTasks}
          />
        </Panel>
        <Panel title="重点关注">
          <InsightRow
            label="结果依据"
            text={`同期间同范围任务队列，全部业务任务 ${summary.all_tasks ?? "未知"} 项，符合准入 ${summary.eligible ?? "未知"} 项。`}
            target="B16"
          />
          <InsightRow
            label="质量与完成"
            text={`业务完成 ${summary.completed ?? "未知"} 项，质量认可 ${summary.quality_accepted ?? "未知"} 项。`}
            target="B16"
          />
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="结果记录">
          <Facts
            fields={{
              队列名称: current.definition.name,
              周期: `${current.definition.start_at.slice(0, 10)} 至 ${current.definition.end_at.slice(0, 10)}`,
              财务确认:
                financeState === "CONFIRMED"
                  ? "已确认"
                  : financeState === "REJECTED"
                    ? "不予确认"
                    : "待核验",
              数据时点: current.definition.start_at,
            }}
          />
          <div className="actions">
            <Link className="text-button" to="/B17">
              价值核验
            </Link>
          </div>
        </Panel>
      </div>
    </section>
  );
}

import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ActionButton,
  InsightRow,
  RecordTable,
  ReportScreen,
  type ScreenDefinition,
  type TableRow,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import {
  explainMetric,
  listIssues,
  queryMetrics,
  type MetricQueryInput,
  type MetricReport,
} from "./api";
import {
  drawTrend,
  exportCsv,
  formatNumber,
  formatTime,
  StateView,
  unitValue,
} from "./support";

const screen: ScreenDefinition = {
  screen_id: "E01",
  title: "经营分析",
  module: "经营分析",
  layout: "report",
  fields: [],
  sections: [
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "A01", label: "智能体中心", href: "#A01" },
    { id: "E01", label: "经营分析", href: "#E01" },
  ],
  primary_action: "查询指标",
  role: "经营人员",
};

const SCOPES = ["广东运营中心", "广州天河运营组"];

function reportRows(report: MetricReport): TableRow[] {
  return report.ranking.map((item) => ({
    cells: [
      item.store_name,
      `${formatNumber(item.value)} 元`,
      item.delta ?? "—",
      `¥${formatNumber(
        String(
          Math.round(
            (Number(item.value) / Math.max(1, Number(item.order_value))) * 100,
          ) / 100,
        ),
      )}`,
      item.status,
    ],
    record: item,
    target: "E02",
  }));
}

export function AnalysisReportPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [draft, setDraft] = useState({
    scope: SCOPES[0]!,
    from: "2026-11-01",
    to: "2026-11-07",
  });
  const [filters, setFilters] = useState(draft);
  const [storeId, setStoreId] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const input: MetricQueryInput = useMemo(
    () => ({
      metric_codes: [
        "net_sales",
        "orders",
        "average_order_value",
        "gross_margin",
      ],
      scope_label: filters.scope,
      store_ids: storeId === "" ? [] : [storeId],
      from_date: filters.from,
      to_date: filters.to,
    }),
    [filters, storeId],
  );
  const query = useQuery({
    queryKey: resourceKey(context, "metric-report", input),
    queryFn: ({ signal }) => queryMetrics(api, input, signal),
  });
  const explainMutation = useMutation({
    mutationFn: (qId: string) =>
      explainMetric(
        api,
        { query_id: qId, metric_code: "net_sales" },
        new AbortController().signal,
      ),
  });
  const issuesMutation = useMutation({
    mutationFn: () =>
      listIssues(api, { limit: 10 }, new AbortController().signal),
  });

  if (query.isPending) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  const report = query.data;
  if (report.ranking.length === 0)
    return <StateView pending={false} error={null} empty>{null}</StateView>;
  const metrics = report.metrics.map((metric) => ({
    label: metric.label,
    value: unitValue(metric.value, metric.unit),
    ...(metric.delta === null ? {} : { delta: metric.delta }),
    icon: "chart-no-axes-combined",
  }));
  const growth = report.ranking[0];
  const attention = report.ranking.find((item) => item.status !== "正常");
  const queryId = report.query_id;
  return (
    <>
      <ReportScreen
        screen={screen}
        sections={screen.sections}
        currentSection="E01"
        actions={
          <>
            <ActionButton
              label="导出报告"
              action="export"
              icon={<span aria-hidden="true">↥</span>}
              onClick={() =>
                exportCsv("经营分析", [
                  ["门店", "净销售额", "同比", "订单", "状态", "数据时点"],
                  ...report.ranking.map((item) => [
                    item.store_name,
                    item.value,
                    item.delta ?? "",
                    item.order_value,
                    item.status,
                    report.data_as_of,
                  ]),
                ])
              }
            />
            <ActionButton
              label="查询指标"
              action="refresh"
              primary
              onClick={() => {
                if (draft.from > draft.to) {
                  setFormError("结束日期应晚于开始日期");
                  return;
                }
                setFormError(null);
                setFilters(draft);
              }}
            />
          </>
        }
        query={{
          scopeLabel: "组织",
          scopes: SCOPES,
          scope: draft.scope,
          onScopeChange: (scope) => setDraft({ ...draft, scope }),
          from: draft.from,
          to: draft.to,
          onFromChange: (from) => setDraft({ ...draft, from }),
          onToChange: (to) => setDraft({ ...draft, to }),
          updatedAt: formatTime(report.data_as_of).slice(11, 16),
        }}
        metrics={metrics}
        chart={{
          title: "销售趋势",
          chartId: "report-trend",
          type: "line",
          ariaLabel: `净销售额（元）：${report.trend.map((item) => item.value).join("、")}`,
          data: report.trend,
          draw: drawTrend,
        }}
        aside={{
          title: "重点关注",
          children: (
            <>
              {formError ? (
                <p className="caption" role="alert">
                  {formError}
                </p>
              ) : null}
              {report.quality_state !== "Verified" ? (
                <p className="caption" role="status">
                  {report.quality_label}：{report.missing_reason}
                </p>
              ) : null}
              {growth ? (
                <InsightRow
                  label="天河区域保持增长"
                  text={`${growth.store_name}净销售额较上周提升 ${growth.delta ?? "—"}，成交订单保持增长。`}
                  target="E02"
                  href={`#E02?query=${encodeURIComponent(queryId)}&metric=net_sales`}
                />
              ) : null}
              {attention ? (
                <InsightRow
                  label="经营异常待核查"
                  text={`${attention.store_name}销售同比 ${attention.delta ?? "—"}，需要结合客流与活动周期核查。`}
                  target="E03"
                  href={`#E03?query=${encodeURIComponent(queryId)}&metric=net_sales`}
                />
              ) : null}
              <div className="form-actions">
                <ActionButton
                  action="explain-metric"
                  label={explainMutation.isPending ? "模型解读中..." : "模型解读指标"}
                  onClick={() => explainMutation.mutate(queryId)}
                />
                <ActionButton
                  action="list-issues"
                  label={issuesMutation.isPending ? "加载事项..." : "查看已建事项"}
                  onClick={() => issuesMutation.mutate()}
                />
              </div>
              {explainMutation.error ? <ErrorPanel error={explainMutation.error} /> : null}
              {explainMutation.data ? (
                <div className="panel-note">
                  <strong>
                    {explainMutation.data.metric_name}（{explainMutation.data.model_version}）
                  </strong>
                  <p>{explainMutation.data.summary}</p>
                  <p className="caption">
                    驱动因素：{explainMutation.data.drivers.join("；") || "无"}
                  </p>
                  <p className="caption">
                    建议动作：{explainMutation.data.recommended_actions.join("；") || "无"}
                  </p>
                </div>
              ) : null}
              {issuesMutation.error ? <ErrorPanel error={issuesMutation.error} /> : null}
              {issuesMutation.data ? (
                <div className="panel-note">
                  <strong>已建经营事项（共 {issuesMutation.data.total} 项）</strong>
                  {issuesMutation.data.items.length === 0 ? (
                    <p className="caption">暂无已建异常核查事项。</p>
                  ) : (
                    issuesMutation.data.items.map((item) => (
                      <InsightRow
                        key={item.issue_id}
                        label={`${item.issue_number} · ${item.status_label}`}
                        text={`${item.name}（负责人：${item.owner_name}）`}
                        target="E03"
                        href={`#E03?issue=${encodeURIComponent(item.issue_id)}&query=${encodeURIComponent(item.query_id)}&metric=${encodeURIComponent(item.metric_code)}`}
                      />
                    ))
                  )}
                </div>
              ) : null}
            </>
          ),
        }}
        results={{
          title: "门店经营排行",
          children: (
            <>
              <label className="field">
                门店
                <select
                  className="select"
                  aria-label="门店"
                  value={storeId}
                  onChange={(event) => setStoreId(event.target.value)}
                >
                  <option value="">全部门店</option>
                  {report.stores.map((store) => (
                    <option key={store.store_id} value={store.store_id}>
                      {store.store_name}
                    </option>
                  ))}
                </select>
              </label>
              <RecordTable
                columns={[
                  { header: "门店" },
                  { header: "净销售额" },
                  { header: "同比" },
                  { header: "客单价" },
                  { header: "状态", pill: true },
                ]}
                rows={reportRows(report)}
                target="E02"
                onOpen={(row) => {
                  const record = row.record as
                    | { store_id?: string }
                    | undefined;
                  if (record?.store_id)
                    navigate(
                      `/E02?query=${encodeURIComponent(queryId)}&metric=net_sales&store=${encodeURIComponent(record.store_id)}`,
                    );
                }}
              />
            </>
          ),
        }}
      />
      <p className="sr-only" role="status">
        当前范围 {filters.scope}，指标版本 {report.metric_version}，来源{" "}
        {report.source_version}
      </p>
    </>
  );
}

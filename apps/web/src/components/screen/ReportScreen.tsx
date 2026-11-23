import type { ReactNode } from "react";
import { ChartBox } from "./ChartBox";
import type { ChartDraw, ChartType } from "./ChartBox";
import { Metrics, Panel } from "./Panel";
import { PageHead } from "./PageHead";
import { SectionNav } from "./SectionNav";
import type { MetricItem, ScreenDefinition, SectionItem } from "./types";

export interface ReportScreenProps {
  screen: ScreenDefinition;
  parent?: SectionItem | undefined;
  actions: ReactNode;
  sections?: SectionItem[] | undefined;
  currentSection?: string | undefined;
  query: {
    scopeLabel?: string;
    scopes: string[];
    scope: string;
    onScopeChange: (scope: string) => void;
    from: string;
    to: string;
    onFromChange: (value: string) => void;
    onToChange: (value: string) => void;
    updatedAt: string;
  };
  metrics: MetricItem[];
  chart: {
    title: string;
    chartId?: string;
    type?: ChartType;
    ariaLabel: string;
    data?: unknown;
    draw?: ChartDraw | undefined;
  };
  aside: {
    title: string;
    children: ReactNode;
  };
  results: {
    title: string;
    children: ReactNode;
  };
}

/**
 * 报告页，对应原型 `reportPage()`（app.js:76）。
 * 结构：标题区 → 查询条 → 指标 → 栏目 → 图表与重点关注 → 结果记录。
 */
export function ReportScreen({
  screen,
  parent,
  actions,
  sections,
  currentSection,
  query,
  metrics,
  chart,
  aside,
  results,
}: ReportScreenProps) {
  return (
    <>
      <PageHead title={screen.title} back={parent} actions={actions} />
      <div className="query-bar">
        <label>
          {query.scopeLabel ?? "组织"}
          <select
            className="select"
            id="report-scope"
            value={query.scope}
            onChange={(event) => query.onScopeChange(event.target.value)}
          >
            {query.scopes.map((scope) => (
              <option key={scope}>{scope}</option>
            ))}
          </select>
        </label>
        <label>
          开始日期
          <input
            type="date"
            id="date-from"
            value={query.from}
            onChange={(event) => query.onFromChange(event.target.value)}
          />
        </label>
        <label>
          结束日期
          <input
            type="date"
            id="date-to"
            value={query.to}
            onChange={(event) => query.onToChange(event.target.value)}
          />
        </label>
        <span className="caption">更新于 {query.updatedAt}</span>
      </div>
      <Metrics items={metrics} />
      <SectionNav
        items={sections ?? screen.sections}
        currentId={currentSection ?? screen.screen_id}
      />
      <div className="grid-two section-space">
        <Panel title={chart.title}>
          <ChartBox
            chartId={chart.chartId}
            type={chart.type}
            ariaLabel={chart.ariaLabel}
            data={chart.data}
            draw={chart.draw}
          />
        </Panel>
        <Panel title={aside.title}>{aside.children}</Panel>
      </div>
      <div className="section-space">
        <Panel title={results.title}>{results.children}</Panel>
      </div>
    </>
  );
}

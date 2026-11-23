import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { JSDOM } from "jsdom";
import type {
  ScreenDefinition,
  SectionItem,
} from "../../apps/web/src/components/screen/types";

const dom = new JSDOM("<!doctype html><html><body></body></html>", {
  url: "http://localhost/",
  pretendToBeVisual: true,
});
Object.assign(globalThis, {
  window: dom.window,
  document: dom.window.document,
  HTMLElement: dom.window.HTMLElement,
  Element: dom.window.Element,
  Node: dom.window.Node,
  MutationObserver: dom.window.MutationObserver,
  requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
  cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
  IS_REACT_ACT_ENVIRONMENT: true,
});

const { render, cleanup } = await import("@testing-library/react");
const ui = await import("../../apps/web/src/components/screen/index.ts");

function rootClasses(container: HTMLElement) {
  return [...container.children].map((node) => node.className);
}

function classNames(container: ParentNode, selector: string) {
  return [...container.querySelectorAll(selector)].map((node) => node.className);
}

function text(node: Element | null) {
  return (node?.textContent ?? "").replace(/\s+/g, " ").trim();
}

const noop = () => undefined;
const sections: SectionItem[] = [
  { id: "R01", label: "任务列表" },
  { id: "R02", label: "任务详情" },
];
const screen: ScreenDefinition = {
  screen_id: "R01",
  title: "任务列表",
  module: "运行与治理",
  layout: "list",
  fields: [],
  sections,
  primary_action: "新建任务",
  role: "员工",
};

test("Toolbar 每种状态只保留一个筛选入口并保留选中项", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.Toolbar
      statuses={["全部", "运行中", "已完成", "运行中"]}
      activeStatus="全部"
      onStatusChange={noop}
      query=""
      onQueryChange={noop}
      onExport={noop}
    />,
  );
  assert.deepEqual(
    view.getAllByRole("tab").map((tab) => tab.textContent),
    ["全部", "运行中", "已完成"],
  );
  assert.equal(view.getByRole("tab", { selected: true }).textContent, "全部");
});

test("ListScreen 根节点按 head、toolbar、record-results 顺序输出，表格与分页位于 panel 内", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.ListScreen
      screen={{ ...screen, screen_id: "W01", title: "我的工作", layout: "list" }}
      sections={[]}
      toolbar={{
        statuses: ["已完成", "运行中"],
        activeStatus: "全部",
        onStatusChange: noop,
        query: "",
        onQueryChange: noop,
        onExport: noop,
      }}
      table={{
        columns: [{ header: "任务" }, { header: "状态" }],
        rows: [
          {
            cells: ["RUN-1107-0842", "已完成"],
            record: ["RUN-1107-0842"],
            target: "R02",
          },
        ],
        target: "R02",
      }}
      pagination={{
        total: 1,
        page: 1,
        pageSize: 8,
        onPageChange: noop,
        onPageSizeChange: noop,
      }}
      empty={{ onClear: noop }}
    />,
  );

  // app.js:74 的顺序为 head()、toolbar()、#record-results。
  assert.deepEqual(rootClasses(view.container).filter(Boolean), [
    "page-head",
    "toolbar",
  ]);
  assert.equal(view.container.lastElementChild?.id, "record-results");

  // app.js:63 的 panel 内依次为 table() 与 pagination()。
  const results = view.container.querySelector("#record-results")!;
  assert.deepEqual(rootClasses(results as HTMLElement), ["panel"]);
  const panel = results.querySelector(".panel")!;
  assert.deepEqual(rootClasses(panel as HTMLElement), [
    "table-wrap",
    "table-footer pagination",
  ]);
  assert.deepEqual(
    [
      ...rootClasses(view.container).filter(Boolean),
      ...rootClasses(panel as HTMLElement),
    ],
    ["page-head", "toolbar", "table-wrap", "table-footer pagination"],
  );
});

test("ListScreen 带指标与栏目时按 head、metrics、sections、toolbar 顺序输出", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.ListScreen
      screen={screen}
      metrics={[{ label: "今日任务", value: "842", delta: "+12.6%", icon: "zap" }]}
      toolbar={{
        statuses: [],
        activeStatus: "全部",
        onStatusChange: noop,
        query: "",
        onQueryChange: noop,
        onExport: noop,
      }}
      table={{ columns: [{ header: "任务" }], rows: [], target: "R02" }}
      pagination={{
        total: 0,
        page: 1,
        pageSize: 8,
        onPageChange: noop,
        onPageSizeChange: noop,
      }}
      empty={{ onClear: noop }}
    />,
  );
  assert.deepEqual(rootClasses(view.container).filter(Boolean), [
    "page-head",
    "metric-grid",
    "section-nav",
    "toolbar",
  ]);
  assert.equal(view.container.lastElementChild?.id, "record-results");
  assert.deepEqual(
    rootClasses(view.container.querySelector("#record-results") as HTMLElement),
    ["empty"],
  );
});

test("DetailScreen 根节点按 head、sections、grid-two 顺序输出", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.DetailScreen
      screen={{ ...screen, screen_id: "R02", title: "任务详情", layout: "detail" }}
      primaryHref="#R03"
      fields={[
        { name: "任务编号", value: "RUN-1107-0842" },
        { name: "运行状态", value: "运行中" },
      ]}
      activity={[{ avatar: "李", name: "李晓晴", description: "查看当前记录" }]}
    />,
  );
  assert.deepEqual(rootClasses(view.container), [
    "page-head",
    "section-nav",
    "grid-two",
  ]);
  const grid = view.container.querySelector(".grid-two")!;
  assert.equal(grid.children[0]?.className, "panel panel-pad");
  assert.equal(grid.children[1]?.tagName, "ASIDE");
  assert.equal(text(grid.querySelector(".panel-head h2")), "基本信息");
  assert.equal(text(grid.querySelector(".activity b")), "李晓晴");
});

test("FormScreen 根节点按 head、sections、configuration 顺序输出", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.FormScreen
      screen={{ ...screen, screen_id: "W05", title: "服务转交", layout: "form" }}
      parent={{ id: "W03", label: "知识回答" }}
      fields={[
        { name: "问题类型", value: "经营数据核查" },
        { name: "处理期限", value: "2026-11-08" },
      ]}
      onFieldChange={noop}
      onSubmit={noop}
      onCancel={noop}
      operator="李晓晴"
      updatedAt="今天 10:28"
    />,
  );
  assert.deepEqual(rootClasses(view.container), [
    "page-head",
    "section-nav",
    "configuration",
  ]);
  const configuration = view.container.querySelector(".configuration")!;
  assert.equal(configuration.children[0]?.className, "panel panel-pad");
  assert.equal(configuration.children[1]?.tagName, "ASIDE");
  assert.equal(configuration.querySelector("form#business-form")?.id, "business-form");
});

test("ReportScreen 根节点按 head、query-bar、metrics、sections、grid-two、section-space 顺序输出", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.ReportScreen
      screen={{ ...screen, screen_id: "E01", title: "经营分析", layout: "report" }}
      actions={<ui.ActionButton label="导出报告" action="export" />}
      query={{
        scopes: ["广东运营中心", "广州天河运营组"],
        scope: "广东运营中心",
        onScopeChange: noop,
        from: "2026-11-01",
        to: "2026-11-07",
        onFromChange: noop,
        onToChange: noop,
        updatedAt: "10:25",
      }}
      metrics={[{ label: "净销售额", value: "¥2,846,280", delta: "+8.6%" }]}
      chart={{ title: "销售趋势", ariaLabel: "净销售额（元）：2164280" }}
      aside={{ title: "重点关注", children: null }}
      results={{ title: "门店经营排行", children: null }}
    />,
  );
  assert.deepEqual(rootClasses(view.container), [
    "page-head",
    "query-bar",
    "metric-grid",
    "section-nav",
    "grid-two section-space",
    "section-space",
  ]);
  assert.equal(
    view.container.querySelector("#report-scope")?.getAttribute("class"),
    "select",
  );
  assert.equal(
    view.container.querySelector<HTMLInputElement>("#date-from")?.value,
    "2026-11-01",
  );
  assert.equal(text(view.container.querySelector(".query-bar .caption")), "更新于 10:25");
});

test("ReviewScreen 根节点按 head、sections、review-layout 顺序输出", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.ReviewScreen
      screen={{ ...screen, screen_id: "B13", title: "验收记录", layout: "review" }}
      fields={[
        { name: "验收项目", value: "经营日报 v2.4" },
        { name: "样本数量", value: 120 },
      ]}
      documentSource="业务系统记录 · 2026-11-07 10:24"
      onSubmit={noop}
    />,
  );
  assert.deepEqual(rootClasses(view.container), [
    "page-head",
    "section-nav",
    "review-layout",
  ]);
  const layout = view.container.querySelector(".review-layout")!;
  assert.deepEqual(rootClasses(layout as HTMLElement), ["", ""]);
  assert.equal(layout.querySelectorAll(":scope > section").length, 2);
  assert.equal(
    layout.querySelector(":scope > section .panel-head h2")?.textContent,
    "原始记录",
  );
});

test("TraceScreen 根节点按 head、sections、grid-two 顺序输出", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.TraceScreen
      screen={{ ...screen, screen_id: "R05", title: "运行追踪", layout: "trace" }}
      phases={[
        {
          id: "step-1",
          label: "任务创建",
          state: "completed",
          at: "10:24:00",
          description: "员工身份与授权确认",
          target: "R06",
        },
      ]}
      fields={[{ name: "Run", value: "RUN-1107-0842" }]}
    />,
  );
  assert.deepEqual(rootClasses(view.container), [
    "page-head",
    "section-nav",
    "grid-two",
  ]);
  const grid = view.container.querySelector(".grid-two")!;
  assert.deepEqual(rootClasses(grid as HTMLElement), [
    "panel panel-pad",
    "panel panel-pad",
  ]);
  assert.deepEqual(
    [...grid.querySelectorAll(".panel-head h2")].map(text),
    ["执行时间线", "调用信息"],
  );
});

test("ConfirmationScreen 根节点按 head、sections、confirmation-card 顺序输出", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.ConfirmationScreen
      screen={{ ...screen, screen_id: "D06", title: "应用停用", layout: "dialog" }}
      fields={[{ name: "应用", value: "门店经营日报" }]}
      onCancel={noop}
      onConfirm={noop}
    />,
  );
  assert.deepEqual(rootClasses(view.container), [
    "page-head",
    "section-nav",
    "confirmation-card panel panel-pad",
  ]);
  const card = view.container.querySelector(".confirmation-card")!;
  assert.deepEqual(
    [...card.children].map((node) => node.tagName),
    ["SPAN", "H2", "DL", "DIV"],
  );
  assert.deepEqual(rootClasses(card as HTMLElement).filter(Boolean), [
    "icon-tile",
    "facts",
    "form-actions",
  ]);
  assert.equal(text(card.querySelector("h2")), "应用停用");
});

test("SectionNav 只给当前栏目添加 selected", (t) => {
  t.after(cleanup);
  const view = render(<ui.SectionNav items={sections} currentId="R02" />);
  assert.deepEqual(classNames(view.container, "a.section-link"), [
    "section-link",
    "section-link selected",
  ]);
  cleanup();
  const empty = render(<ui.SectionNav items={[]} />);
  assert.equal(empty.container.querySelector(".section-nav"), null);
});

test("Facts 按布尔与数组规则输出 dt 与 dd", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.Facts
      fields={{
        自动运行: true,
        外部访问: false,
        可见范围: ["全部", "部分"],
        责任人: "李晓晴",
      }}
    />,
  );
  const facts = view.container.querySelector("dl.facts")!;
  assert.deepEqual(
    [...facts.querySelectorAll("dt")].map(text),
    ["自动运行", "外部访问", "可见范围", "责任人"],
  );
  assert.deepEqual(
    [...facts.querySelectorAll("dd")].map(text),
    ["已开启", "已关闭", "全部", "李晓晴"],
  );
  assert.deepEqual(
    [...facts.children].map((node) => node.tagName),
    ["DIV", "DIV", "DIV", "DIV"],
  );
});

test("Metrics 输出 metric-grid、metric-label、metric-number 与增量", (t) => {
  t.after(cleanup);
  const view = render(
    <ui.Metrics
      items={[
        { label: "今日任务", value: "842", delta: "+12.6%", icon: "zap" },
        { label: "完成率", value: "98.4%" },
      ]}
    />,
  );
  const grid = view.container.querySelector("div.metric-grid")!;
  assert.equal(grid.children.length, 2);
  const metrics = [...grid.querySelectorAll(".metric")];
  assert.deepEqual(rootClasses(metrics[0] as HTMLElement), [
    "metric-label",
    "metric-number",
  ]);
  assert.equal(text(metrics[0]!.querySelector(".metric-label")), "今日任务");
  assert.equal(
    metrics[0]!.querySelector(".metric-label img")?.getAttribute("src"),
    "/prototype/assets/icons/zap.svg",
  );
  assert.equal(text(metrics[0]!.querySelector(".metric-number")), "842+12.6%");
  assert.equal(text(metrics[0]!.querySelector("small")), "+12.6%");
  assert.equal(metrics[1]!.querySelector("small"), null);
});

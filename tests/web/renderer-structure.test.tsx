import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { JSDOM } from "jsdom";
import type { ScreenDefinition } from "../../apps/web/src/components/screen/types";

function signature(node: Element) {
  const tag = node.tagName.toLowerCase();
  const id = node.id ? `#${node.id}` : "";
  const className =
    typeof node.className === "string" && node.className
      ? `.${node.className.split(/\s+/).join(".")}`
      : "";
  return `${tag}${id}${className}`;
}

function children(node: Element) {
  return [...node.children].map(signature);
}

function text(node: Element | null) {
  return (node?.textContent ?? "").replace(/\s+/g, " ").trim();
}

test("AC-WEB-RENDERER 原型通用渲染层结构与状态", async (t) => {
  const dom = new JSDOM(
    "<!doctype html><html><body><div id='root'></div></body></html>",
    { url: "http://127.0.0.1/", pretendToBeVisual: true },
  );
  Object.assign(globalThis, {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    Element: dom.window.Element,
    MutationObserver: dom.window.MutationObserver,
    requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
    cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const { render, cleanup, fireEvent } = await import("@testing-library/react");
  const ui = await import("../../apps/web/src/components/screen/index");
  t.after(() => {
    cleanup();
    dom.window.close();
  });

  const noop = () => undefined;
  const sections = [
    { id: "W05", label: "服务转交" },
    { id: "W06", label: "计划" },
  ];
  const parent = { id: "W03", label: "知识回答" };
  const baseScreen: ScreenDefinition = {
    screen_id: "W05",
    title: "服务转交",
    module: "工作空间",
    layout: "form",
    fields: [
      { name: "问题类型", value: "经营数据核查" },
      { name: "关联任务", value: "RUN-1107-0842" },
      { name: "接收岗位", value: "数据管理" },
      { name: "责任人", value: "赵诚" },
      { name: "处理期限", value: "2026-11-08" },
      { name: "授权内容", value: "销售汇总及指标定义，不包含会员明细" },
    ],
    sections,
    primary_action: "确认转交",
    role: "员工",
  };

  await t.test("PageHead 输出标题区与返回链接", () => {
    const view = render(
      <ui.PageHead
        title="服务转交"
        back={parent}
        actions={<ui.PrimaryAction label="确认转交" href="#W06" />}
      />,
    );
    const head = view.container.querySelector(".page-head");
    assert.ok(head);
    assert.deepEqual(children(head), ["div.title-group", "div.actions"]);
    assert.deepEqual(children(head.querySelector(".title-group")!), [
      "a.back-link",
      "h1",
    ]);
    const back = head.querySelector(".back-link")!;
    assert.equal(back.getAttribute("href"), "#W03");
    assert.equal(back.getAttribute("aria-label"), "返回知识回答");
    assert.equal(back.querySelector("img")!.getAttribute("src"), "/prototype/assets/icons/arrow-up.svg");
    assert.equal(text(head.querySelector("h1")), "服务转交");
    assert.deepEqual(children(head.querySelector(".actions")!), [
      "a.button.primary",
    ]);
    assert.equal(head.querySelector("a.button.primary")!.getAttribute("href"), "#W06");
    view.unmount();
  });

  await t.test("SectionNav 输出模块栏目与 selected", () => {
    const view = render(
      <ui.SectionNav items={sections} currentId="W05" />,
    );
    const nav = view.container.querySelector(".section-nav");
    assert.ok(nav);
    assert.equal(nav.getAttribute("aria-label"), "模块功能");
    assert.deepEqual(children(nav), [
      "a.section-link.selected",
      "a.section-link",
    ]);
    assert.equal(nav.querySelector("a")!.getAttribute("href"), "#W05");
    assert.equal(text(nav), "服务转交计划");
    view.unmount();
  });

  await t.test("Toolbar 输出筛选标签、搜索与导出", () => {
    const view = render(
      <ui.Toolbar
        statuses={["已完成", "运行中"]}
        activeStatus="全部"
        onStatusChange={noop}
        query="RUN-1107"
        onQueryChange={noop}
        onExport={noop}
      />,
    );
    const toolbar = view.container.querySelector(".toolbar");
    assert.ok(toolbar);
    assert.deepEqual(children(toolbar), ["div.filter-tabs", "div.filters"]);
    const tabs = [...toolbar.querySelectorAll(".tab")];
    assert.deepEqual(
      tabs.map((tab) => [text(tab), tab.getAttribute("aria-selected"), tab.getAttribute("tabindex")]),
      [
        ["全部", "true", "0"],
        ["已完成", "false", "-1"],
        ["运行中", "false", "-1"],
      ],
    );
    assert.equal(tabs[0]!.className, "tab active");
    assert.equal(tabs[1]!.getAttribute("data-filter"), "已完成");
    assert.deepEqual(children(toolbar.querySelector(".filters")!), [
      "label.search-field",
      "button.button",
    ]);
    const search = toolbar.querySelector("label.search-field")!;
    assert.equal(search.querySelector("input")!.id, "record-search");
    assert.equal(search.querySelector("input")!.getAttribute("placeholder"), "搜索名称、编号、负责人");
    assert.equal(search.querySelector("input")!.value, "RUN-1107");
    assert.equal(toolbar.querySelector("button.button")!.getAttribute("data-action"), "export");
    assert.equal(text(toolbar.querySelector("button.button")), "导出");
    view.unmount();
  });

  await t.test("RecordTable 输出表头、记录按钮、状态标签与行箭头", () => {
    const columns = [
      { header: "任务" },
      { header: "业务域" },
      { header: "责任人" },
      { header: "运行状态" },
      { header: "更新时间" },
      { header: "费用" },
    ];
    const rows = [
      {
        cells: ["RUN-1107-0842", "门店经营日报生成", "李晓晴", "已完成", "10:24", "¥0.86"],
        record: ["RUN-1107-0842", "门店经营日报生成"],
      },
    ];
    const view = render(
      <ui.RecordTable columns={columns} rows={rows} target="R02" />,
    );
    const wrap = view.container.querySelector(".table-wrap");
    assert.ok(wrap);
    assert.deepEqual(children(wrap), ["table"]);
    const headCells = [...wrap.querySelectorAll("thead th")];
    assert.deepEqual(headCells.map(text), [
      "任务",
      "业务域",
      "责任人",
      "运行状态",
      "更新时间",
      "费用",
      "操作",
    ]);
    assert.equal(headCells[0]!.getAttribute("scope"), "col");
    const cells = [...wrap.querySelectorAll("tbody td")];
    assert.equal(cells.length, 7);
    assert.equal(cells[0]!.querySelector("button")!.className, "table-record");
    assert.equal(cells[0]!.querySelector("button")!.getAttribute("data-target"), "R02");
    assert.equal(
      cells[0]!.querySelector("button")!.getAttribute("data-record"),
      JSON.stringify(rows[0]!.record),
    );
    assert.equal(cells[3]!.querySelector("span")!.className, "pill green");
    assert.equal(cells[5]!.querySelector(".pill"), null);
    const arrow = wrap.querySelector(".row-arrow")!;
    assert.equal(arrow.getAttribute("aria-label"), "查看RUN-1107-0842");
    assert.equal(text(arrow), "→");
    view.unmount();
  });

  await t.test("pill 颜色判定与原型 pill() 一致", () => {
    assert.equal(ui.pillClass("待审核"), "pill amber");
    assert.equal(ui.pillClass("待发布"), "pill amber");
    assert.equal(ui.pillClass("异常"), "pill amber");
    assert.equal(ui.pillClass("失败"), "pill amber");
    assert.equal(ui.pillClass("存在差异"), "pill amber");
    assert.equal(ui.pillClass("离线"), "pill amber");
    assert.equal(ui.pillClass("缺货"), "pill amber");
    assert.equal(ui.pillClass("已退回"), "pill amber");
    assert.equal(ui.pillClass("已完成"), "pill green");
    assert.equal(ui.pillClass("正常"), "pill green");
    assert.equal(ui.pillClass("已发布"), "pill green");
    assert.equal(ui.pillClass("通过"), "pill green");
    assert.equal(ui.pillClass("有效"), "pill green");
    assert.equal(ui.pillClass("已启用"), "pill green");
    assert.equal(ui.pillClass("已签收"), "pill green");
    assert.equal(ui.pillClass("已送达"), "pill green");
    assert.equal(ui.pillClass("已接收"), "pill green");
    assert.equal(ui.pillClass("在职"), "pill green");
    assert.equal(ui.pillClass("在线"), "pill green");
    assert.equal(ui.pillClass("运营中"), "pill green");
    assert.equal(ui.pillClass("当前版本"), "pill green");
    assert.equal(ui.pillClass("运行中"), "pill blue");
    assert.equal(ui.pillClass("需处理"), "pill blue");
    assert.equal(ui.pillClass("历史版本"), "pill blue");
  });

  await t.test("Facts 输出布尔与数组显示规则", () => {
    const view = render(
      <ui.Facts
        fields={{
          开启: true,
          关闭: false,
          选项: ["第一项", "第二项"],
          数量: 3,
        }}
      />,
    );
    const facts = view.container.querySelector("dl.facts");
    assert.ok(facts);
    assert.deepEqual(children(facts), [
      "div",
      "div",
      "div",
      "div",
    ]);
    assert.deepEqual(
      [...facts.querySelectorAll("dt")].map(text),
      ["开启", "关闭", "选项", "数量"],
    );
    assert.deepEqual(
      [...facts.querySelectorAll("dd")].map(text),
      ["已开启", "已关闭", "第一项", "3"],
    );
    view.unmount();
  });

  await t.test("Metrics 输出指标名称、数值与增量", () => {
    const view = render(
      <ui.Metrics
        items={[
          { label: "今日任务", value: "842", delta: "+12.6%", icon: "zap" },
          { label: "运行中", value: "28" },
        ]}
      />,
    );
    const grid = view.container.querySelector(".metric-grid");
    assert.ok(grid);
    assert.deepEqual(children(grid), ["div.metric", "div.metric"]);
    const first = grid.querySelector(".metric")!;
    assert.deepEqual(children(first), ["div.metric-label", "div.metric-number"]);
    assert.equal(first.querySelector(".metric-label img")!.getAttribute("src"), "/prototype/assets/icons/zap.svg");
    assert.equal(text(first.querySelector(".metric-label")), "今日任务");
    assert.equal(text(first.querySelector(".metric-number")), "842+12.6%");
    assert.equal(first.querySelector("small")!.textContent, "+12.6%");
    assert.equal(grid.querySelectorAll(".metric")[1]!.querySelector("small"), null);
    view.unmount();
  });

  await t.test("EmptyState 输出搜索图标、标题、说明与清除按钮", () => {
    const view = render(
      <ui.EmptyState title="没有找到相关记录" onClear={noop} />,
    );
    const empty = view.container.querySelector(".empty");
    assert.ok(empty);
    assert.deepEqual(children(empty), ["img", "h3", "p", "button.button"]);
    assert.equal(empty.querySelector("img")!.getAttribute("src"), "/prototype/assets/icons/search.svg");
    assert.equal(text(empty.querySelector("h3")), "没有找到相关记录");
    assert.equal(text(empty.querySelector("p")), "调整筛选条件后重新查询");
    assert.equal(empty.querySelector("button")!.getAttribute("data-action"), "clear");
    assert.equal(text(empty.querySelector("button")), "清除筛选");
    view.unmount();
  });

  await t.test("Pagination 输出页码与禁用态", () => {
    const first = render(
      <ui.Pagination
        total={20}
        page={1}
        pageSize={8}
        onPageChange={noop}
        onPageSizeChange={noop}
      />,
    );
    const footer = first.container.querySelector(".table-footer.pagination");
    assert.ok(footer);
    assert.deepEqual(children(footer), ["span", "div"]);
    assert.equal(text(footer.querySelector(":scope > span")), "共 20 条");
    const buttons = [...footer.querySelectorAll("button")];
    assert.deepEqual(buttons.map(text), ["首页", "上一页", "1", "2", "下一页", "末页"]);
    assert.deepEqual(buttons.map((button) => button.disabled), [
      true,
      true,
      false,
      false,
      false,
      false,
    ]);
    assert.equal(buttons[2]!.className, "button page-number selected");
    assert.equal(buttons[2]!.getAttribute("aria-current"), "page");
    assert.equal(footer.querySelector<HTMLSelectElement>("#page-size")!.value, "8");
    assert.equal(footer.querySelector("#page-jump")!.getAttribute("max"), "3");
    first.unmount();

    const last = render(
      <ui.Pagination
        total={20}
        page={3}
        pageSize={8}
        onPageChange={noop}
        onPageSizeChange={noop}
      />,
    );
    const lastButtons = [...last.container.querySelectorAll("button")];
    assert.deepEqual(lastButtons.map((button) => button.disabled), [
      false,
      false,
      false,
      false,
      true,
      true,
    ]);
    assert.equal(text(last.container.querySelector(".table-footer > div > span")), "3 / 3");
    last.unmount();

    const single = render(
      <ui.Pagination
        total={3}
        page={1}
        pageSize={8}
        onPageChange={noop}
        onPageSizeChange={noop}
      />,
    );
    assert.deepEqual(
      [...single.container.querySelectorAll("button")].map((button) => button.disabled),
      [true, true, false, true, true],
    );
    single.unmount();
  });

  await t.test("Pagination 使用服务端总数和cursor保留原型分页操作", () => {
    let lastRequests = 0;
    const unknown = render(
      <ui.Pagination
        total={null}
        page={1}
        pageSize={8}
        hasNextPage={true}
        onLastPage={() => lastRequests++}
        onPageChange={noop}
        onPageSizeChange={noop}
      />,
    );
    assert.equal(
      text(unknown.container.querySelector(".table-footer > span")),
      "记录总数尚未取得",
    );
    const last = [...unknown.container.querySelectorAll("button")].find(
      (button) => button.textContent === "末页",
    );
    assert.ok(last);
    assert.equal(last.disabled, false);
    fireEvent.click(last);
    assert.equal(lastRequests, 1);
    unknown.unmount();
    const counted = render(
      <ui.Pagination
        total="9007199254740993"
        page={1}
        pageSize={8}
        hasNextPage={true}
        onLastPage={() => lastRequests++}
        onPageChange={noop}
        onPageSizeChange={noop}
      />,
    );
    assert.equal(
      text(counted.container.querySelector(".table-footer > span")),
      "共 9007199254740993 条",
    );
    assert.equal(
      text(counted.container.querySelector(".table-footer > div > span")),
      "1 / 1125899906842625",
    );
    counted.unmount();
  });

  await t.test("EmptyState 与分页之外的记录结果保持 panel 顺序", () => {
    const view = render(
      <ui.ListScreen
        screen={{ ...baseScreen, screen_id: "W01", title: "我的工作", layout: "list", primary_action: "新建任务" }}
        parent={parent}
        metrics={[{ label: "今日任务", value: "842", delta: "+12.6%", icon: "zap" }]}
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
          rows: [{ cells: ["RUN-1107-0842", "已完成"], record: ["RUN-1107-0842"] }],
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
    assert.deepEqual(children(view.container), [
      "div.page-head",
      "div.metric-grid",
      "nav.section-nav",
      "div.toolbar",
      "div#record-results",
    ]);
    const panel = view.container.querySelector("#record-results > .panel")!;
    assert.deepEqual(children(panel), ["div.table-wrap", "div.table-footer.pagination"]);
    view.unmount();
  });

  await t.test("ListScreen 空结果输出 EmptyState", () => {
    const view = render(
      <ui.ListScreen
        screen={{ ...baseScreen, screen_id: "W01", title: "我的工作", layout: "list" }}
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
    assert.deepEqual(children(view.container.querySelector("#record-results")!), [
      "div.empty",
    ]);
    view.unmount();
  });

  await t.test("DetailScreen 输出 grid-two、基本信息与处理记录", () => {
    const view = render(
      <ui.DetailScreen
        screen={{ ...baseScreen, screen_id: "B03", title: "场景详情", layout: "detail", primary_action: "提交评审", role: "业务负责人" }}
        parent={{ id: "B01", label: "需求与价值" }}
        primaryHref="#B09"
        fields={[
          { name: "负责人", value: "李晓晴" },
          { name: "业务域", value: "经营分析" },
        ]}
        activity={[
          { avatar: "李", name: "李晓晴", description: "查看当前记录 · 今天 10:28" },
          { avatar: "系", name: "系统同步", description: "业务记录已更新 · 今天 10:25" },
        ]}
        related={[{ id: "B04", label: "场景证据" }]}
      />,
    );
    assert.deepEqual(children(view.container), [
      "div.page-head",
      "nav.section-nav",
      "div.grid-two",
    ]);
    const grid = view.container.querySelector(".grid-two")!;
    assert.deepEqual(children(grid), ["section.panel.panel-pad", "aside"]);
    const main = grid.querySelector(".panel.panel-pad")!;
    assert.deepEqual(children(main), ["div.panel-head", "dl.facts"]);
    assert.equal(text(main.querySelector("h2")), "基本信息");
    const aside = grid.querySelector("aside")!;
    assert.deepEqual(children(aside), ["section.panel.panel-pad", "div.section-space"]);
    assert.equal(text(aside.querySelector(".panel-head h2")), "处理记录");
    assert.deepEqual(children(aside.querySelector(".activity")!), ["div", "div"]);
    assert.deepEqual(children(aside.querySelector(".activity div")!), ["span.avatar", "p"]);
    assert.equal(text(aside.querySelector(".activity b")), "李晓晴");
    const related = aside.querySelector(".section-space")!;
    assert.deepEqual(children(related), ["section.panel.panel-pad"]);
    assert.equal(text(related.querySelector(".panel-head h2")), "相关记录");
    assert.deepEqual(children(related.querySelector(".related-links")!), ["a.related-link"]);
    view.unmount();
  });

  await t.test("DetailScreen 文档视图与处理进度", () => {
    const view = render(
      <ui.DetailScreen
        screen={{ ...baseScreen, screen_id: "W04", title: "门店经营手册", layout: "detail" }}
        fields={[
          { name: "文档版本", value: "v3.2" },
          { name: "章节", value: "第三章 · 经营日报" },
        ]}
        document={{
          tag: "内部资料",
          title: "门店经营手册",
          body: <p>每日营业结束后核对销售记录。</p>,
        }}
        related={[]}
        timeline={[
          { id: "create", label: "任务创建", state: "completed", at: "10:24:00", description: "员工身份与授权确认", target: "R06" },
        ]}
        timelineHref="#R06"
      />,
    );
    const grid = view.container.querySelector(".grid-two")!;
    const main = grid.querySelector(".panel.panel-pad")!;
    assert.equal(text(main.querySelector("h2")), "正文");
    assert.deepEqual(children(main.querySelector(".document-paper")!), [
      "span.document-tag",
      "h2",
      "p",
    ]);
    const aside = grid.querySelector("aside")!;
    assert.equal(text(aside.querySelector(".panel-head h2")), "资料信息");
    assert.equal(aside.querySelector(".activity"), null);
    const progress = view.container.querySelector(".grid-two + .section-space")!;
    assert.deepEqual(children(progress), ["section.panel.panel-pad"]);
    assert.equal(text(progress.querySelector("h2")), "处理进度");
    assert.deepEqual(children(progress.querySelector(".timeline")!), ["li"]);
    assert.deepEqual(children(progress.querySelector(".timeline li")!), [
      "span.timeline-dot",
      "div",
    ]);
    assert.equal(text(progress.querySelector(".timeline-dot")), "1");
    assert.equal(progress.querySelector(".timeline a")!.getAttribute("href"), "#R06");
    view.unmount();
  });

  await t.test("FormScreen 输出 configuration、form-grid 与 aside", () => {
    const view = render(
      <ui.FormScreen
        screen={baseScreen}
        parent={parent}
        fields={baseScreen.fields}
        onFieldChange={noop}
        onSubmit={noop}
        onCancel={noop}
        operator="李晓晴"
        updatedAt="今天 10:28"
        related={[{ id: "W06", label: "计划" }]}
      />,
    );
    assert.deepEqual(children(view.container), [
      "div.page-head",
      "nav.section-nav",
      "div.configuration",
    ]);
    const configuration = view.container.querySelector(".configuration")!;
    assert.deepEqual(children(configuration), ["section.panel.panel-pad", "aside"]);
    const form = configuration.querySelector("form#business-form")!;
    assert.equal(form.id, "business-form");
    assert.deepEqual(children(form), [
      "h2.form-heading",
      "div.form-grid",
      "div.form-actions",
    ]);
    assert.equal(text(form.querySelector("h2")), "服务转交");
    const grid = form.querySelector(".form-grid")!;
    assert.deepEqual(children(grid), [
      "label.field",
      "label.field",
      "label.field",
      "label.field",
      "label.field",
      "label.field.full",
    ]);
    const date = grid.querySelector("#field-4")!;
    assert.equal(date.getAttribute("type"), "date");
    assert.equal(date.getAttribute("name"), "处理期限");
    assert.equal(date.getAttribute("required"), "");
    const actions = form.querySelector(".form-actions")!;
    assert.deepEqual(children(actions), ["button.button", "button.button.primary"]);
    assert.equal(actions.querySelector("button.button")!.getAttribute("data-action"), "back");
    const aside = configuration.querySelector("aside")!;
    const objectPanel = aside.querySelector(".panel.panel-pad")!;
    assert.deepEqual(children(objectPanel), [
      "div.panel-head",
      "div.context-object",
      "dl.facts",
    ]);
    assert.equal(text(objectPanel.querySelector(".context-object strong")), "经营数据核查");
    assert.equal(
      objectPanel.querySelector(".context-object img")!.getAttribute("src"),
      "/prototype/assets/icons/messages-square.svg",
    );
    assert.deepEqual(
      [...objectPanel.querySelectorAll("dt")].map(text),
      ["责任岗位", "操作人", "更新时间"],
    );
    view.unmount();
  });

  await t.test("ReportScreen 输出查询条、指标、图表与结果记录", () => {
    const view = render(
      <ui.ReportScreen
        screen={{ ...baseScreen, screen_id: "E01", title: "经营分析", layout: "report", primary_action: "查询指标", role: "经营人员" }}
        actions={
          <>
            <ui.ActionButton label="导出报告" action="export" />
            <ui.ActionButton label="查询指标" action="refresh" primary />
          </>
        }
        sections={[]}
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
        metrics={[
          { label: "净销售额", value: "¥2,846,280", delta: "+8.6%", icon: "coins" },
        ]}
        chart={{ title: "销售趋势", ariaLabel: "净销售额（元）：2164280、2341860" }}
        aside={{ title: "重点关注", children: null }}
        results={{ title: "门店经营排行", children: null }}
      />,
    );
    assert.deepEqual(children(view.container), [
      "div.page-head",
      "div.query-bar",
      "div.metric-grid",
      "div.grid-two.section-space",
      "div.section-space",
    ]);
    const queryBar = view.container.querySelector(".query-bar")!;
    assert.deepEqual(children(queryBar), ["label", "label", "label", "span.caption"]);
    assert.equal(text(queryBar.querySelector("label")), "组织广东运营中心广州天河运营组");
    assert.equal(queryBar.querySelector("#report-scope")!.getAttribute("class"), "select");
    assert.equal(queryBar.querySelector<HTMLInputElement>("#date-from")!.value, "2026-11-01");
    assert.equal(text(queryBar.querySelector(".caption")), "更新于 10:25");
    const columns = view.container.querySelectorAll(".grid-two.section-space > .panel.panel-pad");
    assert.equal(columns.length, 2);
    assert.equal(text(columns[0]!.querySelector("h2")), "销售趋势");
    assert.deepEqual(children(columns[0]!.querySelector(".chart-box")!), ["canvas"]);
    const canvas = columns[0]!.querySelector("canvas")!;
    assert.equal(canvas.getAttribute("data-chart"), "line");
    assert.equal(canvas.getAttribute("role"), "img");
    assert.equal(canvas.getAttribute("aria-label"), "净销售额（元）：2164280、2341860");
    assert.equal(text(columns[1]!.querySelector("h2")), "重点关注");
    assert.equal(
      text(
        view.container.querySelector(
          ".grid-two.section-space + .section-space .panel-head h2",
        ),
      ),
      "门店经营排行",
    );
    view.unmount();
  });

  await t.test("ChartBox 只在提供真实数据与回调时绘制", () => {
    let contexts = 0;
    const context = dom.window.HTMLCanvasElement.prototype.getContext;
    dom.window.HTMLCanvasElement.prototype.getContext = function () {
      contexts += 1;
      return null;
    } as typeof context;
    let drawn = 0;
    const view = render(
      <ui.ChartBox
        chartId="report-trend"
        type="doughnut"
        ariaLabel="应用使用分布"
        data={[28, 20, 16, 12, 24]}
        draw={(canvas, data) => {
          drawn += 1;
          assert.equal(canvas.id, "report-trend");
          assert.deepEqual(data, [28, 20, 16, 12, 24]);
        }}
      />,
    );
    assert.equal(drawn, 1);
    assert.equal(contexts, 0);
    const empty = render(<ui.ChartBox ariaLabel="等待真实数据" draw={() => { drawn += 1; }} />);
    assert.equal(drawn, 1);
    assert.equal(empty.container.querySelector("canvas")!.getAttribute("data-chart"), "line");
    view.unmount();
    empty.unmount();
    dom.window.HTMLCanvasElement.prototype.getContext = context;
  });

  await t.test("ReviewScreen 输出复核布局与复核意见表单", () => {
    const view = render(
      <ui.ReviewScreen
        screen={{ ...baseScreen, screen_id: "B13", title: "验收记录", layout: "review", primary_action: "提交验收", role: "业务负责人" }}
        parent={{ id: "B11", label: "独立验收" }}
        primaryHref="#B14"
        fields={[
          { name: "验收项目", value: "经营日报 v2.4" },
          { name: "样本数量", value: 120 },
          { name: "验收决定", value: ["有条件通过", "通过", "不通过"] },
        ]}
        documentSource="业务系统记录 · 2026-11-07 10:24"
        onSubmit={noop}
      />,
    );
    assert.deepEqual(children(view.container), [
      "div.page-head",
      "nav.section-nav",
      "div.review-layout",
    ]);
    const layout = view.container.querySelector(".review-layout")!;
    assert.deepEqual(children(layout), ["section", "section"]);
    const left = layout.querySelector("section")!;
    assert.deepEqual(children(left), ["section.panel.panel-pad"]);
    assert.equal(text(left.querySelector("h2")), "原始记录");
    const paper = left.querySelector(".document-paper")!;
    assert.deepEqual(children(paper), [
      "span.document-tag",
      "h2",
      "dl.facts",
      "div.document-source",
    ]);
    assert.equal(text(paper.querySelector(".document-tag")), "业务记录");
    assert.equal(text(paper.querySelector("h2")), "验收记录");
    assert.equal(text(paper.querySelector(".document-source")), "业务系统记录 · 2026-11-07 10:24");
    const right = layout.querySelectorAll(":scope > section")[1]!;
    assert.deepEqual(children(right), ["section.panel.panel-pad", "div.section-space"]);
    const form = right.querySelector("form#review-form")!;
    assert.deepEqual(children(form), [
      "div.form-grid.review-editable",
      "label.field",
      "label.field.section-space",
      "div.review-checks",
      "div.form-actions",
    ]);
    const editable = form.querySelector(".review-editable")!;
    assert.deepEqual(children(editable), ["label.field", "label.field"]);
    assert.equal(editable.querySelector("#field-1")!.getAttribute("type"), "number");
    assert.equal(editable.querySelector("#field-2")!.tagName, "SELECT");
    assert.deepEqual(
      [...form.querySelector("select[name='决定']")!.querySelectorAll("option")].map(text),
      ["确认当前记录", "退回补充材料", "暂缓处理"],
    );
    assert.equal(form.querySelector("textarea[name='依据']")!.getAttribute("required"), "");
    assert.equal(form.querySelector("input[name='verified']")!.getAttribute("required"), "");
    view.unmount();
  });

  await t.test("ReviewScreen 只读时使用链接并保留相关记录", () => {
    const view = render(
      <ui.ReviewScreen
        screen={{ ...baseScreen, screen_id: "P05", title: "处方材料复核", layout: "review", primary_action: "提交复核" }}
        parent={{ id: "P01", label: "药师资料查询" }}
        primaryHref="#P06"
        fields={[{ name: "材料版本", value: "v1.2" }]}
        readOnly
        related={[{ id: "P06", label: "复核记录" }]}
        documentSource="处方材料第 1 页"
        onSubmit={noop}
      />,
    );
    const head = view.container.querySelector(".page-head")!;
    const primary = head.querySelector(".actions a")!;
    assert.equal(primary.className, "button primary");
    assert.equal(primary.getAttribute("href"), "#P06");
    assert.equal(text(primary), "提交复核");
    assert.equal(view.container.querySelector("form#review-form"), null);
    assert.equal(text(view.container.querySelector(".document-tag")), "v1.2");
    const right = view.container.querySelectorAll(".review-layout > section")[1]!;
    assert.deepEqual(children(right), ["section.panel.panel-pad", "div.section-space"]);
    assert.equal(text(right.querySelector(".section-space h2")), "相关记录");
    view.unmount();
  });

  await t.test("TraceScreen 输出时间线与调用信息两列", () => {
    const view = render(
      <ui.TraceScreen
        screen={{ ...baseScreen, screen_id: "R05", title: "运行追踪", layout: "trace", primary_action: "查看记录" }}
        parent={{ id: "R01", label: "任务列表" }}
        phases={[
          { id: "step-1", label: "任务创建", state: "completed", at: "10:24:00", description: "员工身份与授权确认", target: "R06" },
        ]}
        fields={[
          { name: "Run", value: "RUN-1107-0842" },
          { name: "Trace", value: "tr-1107-a842" },
        ]}
      />,
    );
    assert.deepEqual(children(view.container), [
      "div.page-head",
      "nav.section-nav",
      "div.grid-two",
    ]);
    const panels = [...view.container.querySelectorAll(".grid-two > .panel.panel-pad")];
    assert.equal(panels.length, 2);
    assert.deepEqual(children(panels[0]!), ["div.panel-head", "ol.timeline"]);
    assert.equal(text(panels[0]!.querySelector("h2")), "执行时间线");
    assert.deepEqual(children(panels[1]!), ["div.panel-head", "dl.facts"]);
    assert.equal(text(panels[1]!.querySelector("h2")), "调用信息");
    const headActions = view.container.querySelector(".page-head .actions")!;
    assert.deepEqual(children(headActions), ["button.button"]);
    assert.equal(headActions.querySelector("button")!.getAttribute("data-action"), "export");
    assert.equal(text(headActions.querySelector("button")), "导出记录");
    view.unmount();
  });

  await t.test("ConfirmationScreen 输出确认卡片与操作按钮", () => {
    const view = render(
      <ui.ConfirmationScreen
        screen={{ ...baseScreen, screen_id: "D06", title: "应用停用", layout: "dialog", primary_action: "停用应用", role: "开发者" }}
        fields={[
          { name: "应用", value: "门店经营日报" },
          { name: "停用原因", value: "版本维护" },
        ]}
        onCancel={noop}
        onConfirm={noop}
      />,
    );
    assert.deepEqual(children(view.container), [
      "div.page-head",
      "nav.section-nav",
      "div.confirmation-card.panel.panel-pad",
    ]);
    const card = view.container.querySelector(".confirmation-card")!;
    assert.deepEqual(children(card), [
      "span.icon-tile",
      "h2",
      "dl.facts",
      "div.form-actions",
    ]);
    assert.equal(text(card.querySelector("h2")), "应用停用");
    assert.deepEqual(children(card.querySelector(".form-actions")!), [
      "button.button",
      "button.button.primary",
    ]);
    assert.equal(
      card.querySelector("[data-action='confirm-action']")!.getAttribute("class"),
      "button primary",
    );
    view.unmount();
  });

  await t.test("ConfirmationDialog 按主操作判定 danger", () => {
    const normal = render(
      <ui.ConfirmationDialog
        action="确认转交"
        title="服务转交"
        operator="李晓晴"
        scope="广东运营中心"
        onCancel={noop}
        onConfirm={noop}
      />,
    );
    const normalHead = normal.container.querySelector(".dialog-head")!;
    assert.equal(text(normalHead.querySelector("h2")), "确认提交");
    assert.equal(normalHead.querySelector("button")!.getAttribute("aria-label"), "关闭");
    assert.equal(text(normal.container.querySelector("p")), "确认转交：服务转交");
    assert.deepEqual(
      [...normal.container.querySelectorAll(".form-actions button")].map(text),
      ["返回检查", "确认提交"],
    );
    assert.equal(
      normal.container.querySelector("[data-confirm]")!.getAttribute("class"),
      "button primary",
    );
    normal.unmount();

    const danger = render(
      <ui.ConfirmationDialog
        action="停用应用"
        title="应用停用"
        operator="李晓晴"
        scope="广东运营中心"
        onCancel={noop}
        onConfirm={noop}
      />,
    );
    assert.equal(text(danger.container.querySelector(".dialog-head h2")), "确认操作");
    assert.equal(
      danger.container.querySelector("[data-confirm]")!.getAttribute("class"),
      "button danger",
    );
    assert.equal(text(danger.container.querySelector("[data-confirm]")), "确认操作");
    assert.equal(ui.isDangerAction("停用应用"), true);
    assert.equal(ui.isDangerAction("撤销授权"), true);
    assert.equal(ui.isDangerAction("确认转交"), false);
    danger.unmount();
  });

  await t.test("SystemScreen 输出登录与维护状态", () => {
    const login = render(
      <ui.SystemScreen
        screen={{ ...baseScreen, screen_id: "L01", title: "员工登录", layout: "system", primary_action: "企业登录", role: "员工" }}
        variant="login"
        organization="大药业集团"
        primaryHref="#L02"
      />,
    );
    const card = login.container.querySelector(".login-card")!;
    assert.deepEqual(children(card), [
      "img.login-character",
      "h1",
      "p",
      "div.login-org",
      "a.button.primary",
      "div.login-policy",
    ]);
    assert.equal(text(card.querySelector("h1")), "员工登录");
    assert.equal(text(card.querySelector("p")), "企业工作空间");
    assert.equal(text(card.querySelector(".login-org")), "大药业集团");
    assert.equal(card.querySelector("a.button.primary")!.getAttribute("href"), "#L02");
    assert.equal(text(card.querySelector("a.button.primary")), "企业登录");
    assert.equal(card.querySelector(".login-policy a")!.getAttribute("href"), "#L05");
    login.unmount();

    const maintenance = render(
      <ui.SystemScreen
        screen={{ ...baseScreen, screen_id: "L06", title: "页面暂不可用", layout: "system", primary_action: "返回工作台", role: "员工" }}
        variant="maintenance"
        organization="大药业集团"
        primaryHref="#H01"
      />,
    );
    const state = maintenance.container.querySelector(".system-state")!;
    assert.deepEqual(children(state), ["img", "h1", "p", "div.actions"]);
    assert.equal(text(state.querySelector("h1")), "页面暂不可用");
    assert.equal(text(state.querySelector("p")), "当前服务正在维护，请稍后重试");
    assert.deepEqual(children(state.querySelector(".actions")!), [
      "a.button.primary",
      "a.button",
    ]);
    assert.equal(state.querySelectorAll(".actions a")[1]!.getAttribute("href"), "#X03");
    maintenance.unmount();
  });
});

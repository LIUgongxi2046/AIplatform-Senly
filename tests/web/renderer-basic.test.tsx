import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { JSDOM } from "jsdom";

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

const { render, cleanup, fireEvent, screen, within } = await import(
  "@testing-library/react"
);
const { Pill } = await import("../../apps/web/src/components/screen/Pill");
const { ModuleIcon } = await import(
  "../../apps/web/src/components/screen/icons"
);
const { Facts } = await import("../../apps/web/src/components/screen/Facts");
const { RecordTable } = await import(
  "../../apps/web/src/components/screen/RecordTable"
);
const { Pagination } = await import(
  "../../apps/web/src/components/screen/Pagination"
);
const { PageHead } = await import(
  "../../apps/web/src/components/screen/PageHead"
);
const { EmptyState } = await import(
  "../../apps/web/src/components/screen/EmptyState"
);

test("Pill 按原型正则输出 amber、green、blue 三种颜色", (t) => {
  t.after(cleanup);
  const { container } = render(
    <>
      <Pill value="待处理" />
      <Pill value="已完成" />
      <Pill value="未知" />
      <Pill value="待完成" />
    </>,
  );
  const pills = [...container.querySelectorAll("span.pill")];
  assert.deepEqual(
    pills.map((pill) => pill.className),
    ["pill amber", "pill green", "pill blue", "pill amber"],
  );
  assert.deepEqual(
    pills.map((pill) => pill.textContent),
    ["待处理", "已完成", "未知", "待完成"],
  );
});

test("ModuleIcon 按 screen_id 首字母映射图标资源", (t) => {
  t.after(cleanup);
  const { container } = render(<ModuleIcon screenId="H01" />);
  const image = container.querySelector("img");
  assert.ok(image);
  assert.equal(image.getAttribute("src"), "/assets/icons/house.svg");
  assert.equal(image.getAttribute("alt"), "");
  assert.equal(image.getAttribute("width"), "18");
  assert.equal(image.getAttribute("height"), "18");
});

test("Facts 将布尔显示为已开启/已关闭，数组显示首项", (t) => {
  t.after(cleanup);
  const { container } = render(
    <Facts
      fields={[
        { name: "自动运行", value: true },
        { name: "外部访问", value: false },
        { name: "可见范围", value: ["全部", "部分"] },
      ]}
    />,
  );
  const facts = container.querySelector("dl.facts");
  assert.ok(facts);
  assert.deepEqual(
    [...facts.querySelectorAll("dt")].map((node) => node.textContent),
    ["自动运行", "外部访问", "可见范围"],
  );
  assert.deepEqual(
    [...facts.querySelectorAll("dd")].map((node) => node.textContent),
    ["已开启", "已关闭", "全部"],
  );
});

test("RecordTable 首列输出记录按钮，状态列输出 Pill，末列输出行箭头", (t) => {
  t.after(cleanup);
  let opened = 0;
  const { container } = render(
    <RecordTable
      columns={[{ header: "应用名称" }, { header: "状态" }]}
      rows={[
        {
          cells: ["经营分析", "正常"],
          record: { id: "app-1" },
          target: "D02",
        },
      ]}
      target="D02"
      onOpen={() => {
        opened += 1;
      }}
    />,
  );
  const record = container.querySelector("button.table-record");
  assert.ok(record);
  assert.equal(record.textContent, "经营分析");
  assert.equal(record.getAttribute("data-target"), "D02");
  assert.equal(record.getAttribute("data-record"), JSON.stringify({ id: "app-1" }));
  const pill = container.querySelector("td span.pill");
  assert.ok(pill);
  assert.equal(pill.className, "pill green");
  assert.equal(pill.textContent, "正常");
  const arrow = container.querySelector("button.row-arrow");
  assert.ok(arrow);
  assert.equal(arrow.getAttribute("aria-label"), "查看经营分析");
  fireEvent.click(record);
  assert.equal(opened, 1);
});

test("Pagination 在第一页禁用首页与上一页", (t) => {
  t.after(cleanup);
  render(
    <Pagination
      total={40}
      page={1}
      pageSize={8}
      onPageChange={() => undefined}
      onPageSizeChange={() => undefined}
    />,
  );
  const footer = document.querySelector(".table-footer.pagination");
  assert.ok(footer);
  assert.match(footer.textContent ?? "", /共 40 条/);
  const first = screen.getByRole("button", { name: "首页" }) as HTMLButtonElement;
  const previous = screen.getByRole("button", {
    name: "上一页",
  }) as HTMLButtonElement;
  const next = screen.getByRole("button", { name: "下一页" }) as HTMLButtonElement;
  const last = screen.getByRole("button", { name: "末页" }) as HTMLButtonElement;
  assert.equal(first.disabled, true);
  assert.equal(previous.disabled, true);
  assert.equal(next.disabled, false);
  assert.equal(last.disabled, false);
});

test("PageHead 输出标题、操作区与可选返回链接", (t) => {
  t.after(cleanup);
  const { container } = render(
    <PageHead
      title="运行记录"
      back={{ id: "W01", label: "我的工作" }}
      actions={<button type="button">新建任务</button>}
    />,
  );
  const head = container.querySelector("div.page-head");
  assert.ok(head);
  assert.ok(head.querySelector(".title-group"));
  const back = head.querySelector("a.back-link");
  assert.ok(back);
  assert.equal(back.getAttribute("href"), "#W01");
  assert.equal(back.getAttribute("aria-label"), "返回我的工作");
  assert.equal(head.querySelector("h1")?.textContent, "运行记录");
  const actions = head.querySelector(".actions");
  assert.ok(actions?.querySelector("button"));
});

test("EmptyState 输出搜索图标、标题、说明与清除筛选按钮", (t) => {
  t.after(cleanup);
  let cleared = 0;
  const { container } = render(
    <EmptyState
      title="没有找到相关记录"
      onClear={() => {
        cleared += 1;
      }}
    />,
  );
  const empty = container.querySelector("div.empty");
  assert.ok(empty);
  assert.match(
    empty.querySelector("img")?.getAttribute("src") ?? "",
    /\/assets\/icons\/search\.svg$/,
  );
  assert.equal(empty.querySelector("h3")?.textContent, "没有找到相关记录");
  assert.equal(empty.querySelector("p")?.textContent, "调整筛选条件后重新查询");
  fireEvent.click(within(empty).getByRole("button", { name: "清除筛选" }));
  assert.equal(cleared, 1);
});

/** 原型的页面布局取值，来自 app.js:172 的 renderers 键。 */
export type PageLayout =
  | "overview"
  | "list"
  | "detail"
  | "form"
  | "editor"
  | "conversation"
  | "review"
  | "trace"
  | "report"
  | "dialog"
  | "system";

/**
 * 字段取值。字符串数组对应原型的下拉选项，
 * 布尔值对应原型的开关字段。
 */
export type FieldValue = string | number | boolean | string[];

/** 页面字段条目，顺序决定表单控件的 id（`field-序号`）。 */
export interface FieldEntry {
  name: string;
  value: FieldValue;
}

/** 模块栏目链接，对应原型 `sections()` 的 `section-link`。 */
export interface SectionItem {
  id: string;
  label: string;
  href?: string;
}

/** 页面定义，数据来自 catalog-data.js 页面目录与 fixtures.js 的 PAGE_DATA。 */
export interface ScreenDefinition {
  /** 页面标识，对应 catalog-data.js 的 screen_id。 */
  screen_id?: string;
  title: string;
  module: string;
  layout: PageLayout;
  fields: FieldEntry[];
  sections: SectionItem[];
  primary_action: string;
  role: string;
}

/** 表格列定义，对应原型 `dataset()` 的 headers。 */
export interface TableColumn {
  header: string;
  /** 显式指定是否渲染 `pill`；省略时按表头包含“状态”或“决定”判定。 */
  pill?: boolean;
}

/** 表格单元格取值。 */
export type TableCell = string | number;

/** 表格行定义，`record` 写入 `data-record`，`target` 写入 `data-target`。 */
export interface TableRow {
  cells: TableCell[];
  cellTitles?: (string | undefined)[];
  record?: unknown;
  target?: string;
}

/** 一张表格需要的列、行与默认跳转页面，对应原型 `dataset()` 的返回值。 */
export interface TableDataset {
  columns: TableColumn[];
  rows: TableRow[];
  target?: string;
}

/** 状态标签颜色，对应原型 `pill()` 的三个分支。 */
export type PillTone = "amber" | "green" | "blue";

/** 指标卡条目，对应原型 `metrics()` 的 `[name, value, delta, icon]`。 */
export interface MetricItem {
  label: string;
  value: string;
  delta?: string;
  icon?: string;
}

/** 处理记录条目，对应 detailPage 的 `.activity`。 */
export interface ActivityItem {
  avatar: string;
  name: string;
  description: string;
}

/** 阶段状态取值。 */
export type PhaseStatus =
  | "pending"
  | "running"
  | "waiting"
  | "completed"
  | "failed"
  | "cancelled";

/** 执行阶段，对应原型 `timeline()` 的 `[名称, 时点, 说明]`。 */
export interface PhaseState {
  id: string;
  label: string;
  state: PhaseStatus;
  at?: string;
  description?: string;
  /** 阶段对应的记录页面。 */
  target?: string;
}

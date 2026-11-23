import type { TableColumn } from "./types";

/**
 * 模块图标映射，逐项来源 fixtures.js:236 的 MODULE_ICONS。
 * 键为 screen_id 首字母。
 */
export const MODULE_ICONS: Record<string, string> = {
  H: "house", // fixtures.js:236
  W: "messages-square", // fixtures.js:236
  B: "layout-grid", // fixtures.js:236
  A: "box", // fixtures.js:236
  O: "shopping-bag", // fixtures.js:236
  E: "chart-no-axes-combined", // fixtures.js:236
  I: "package", // fixtures.js:236
  Q: "shield-check", // fixtures.js:236
  P: "shield-check", // fixtures.js:236
  C: "messages-square", // fixtures.js:236
  D: "code-xml", // fixtures.js:236
  M: "layers", // fixtures.js:236
  K: "book-open", // fixtures.js:236
  N: "database", // fixtures.js:236
  T: "layers", // fixtures.js:236
  F: "workflow", // fixtures.js:236
  S: "zap", // fixtures.js:236
  R: "list-todo", // fixtures.js:236
  V: "zap", // fixtures.js:236
  J: "shield-check", // fixtures.js:236
  U: "coins", // fixtures.js:236
  G: "users", // fixtures.js:236
  Z: "monitor", // fixtures.js:236
  X: "settings-2", // fixtures.js:236
  Y: "monitor", // fixtures.js:236
  L: "search", // fixtures.js:236
};

/** 按 screen_id 取模块图标名称，未知模块返回 layers。 */
export function moduleIconName(screenId: string) {
  return MODULE_ICONS[screenId.charAt(0)] ?? "layers";
}

/**
 * 页面到演示数据集键的映射，逐项来源 fixtures.js:235 的 LIST_DATA。
 * 只登记页面与数据集的关系，行数据由调用方注入。
 */
export const LIST_DATA: Record<string, string> = {
  W06: "plans", // fixtures.js:235
  W09: "planRuns", // fixtures.js:235
  W10: "memories", // fixtures.js:235
  W12: "files", // fixtures.js:235
  B01: "scenes", // fixtures.js:235
  B04: "evidence", // fixtures.js:235
  B11: "acceptance", // fixtures.js:235
  B16: "adoption", // fixtures.js:235
  O01: "courses", // fixtures.js:235
  O02: "courses", // fixtures.js:235
  I10: "fulfillment", // fixtures.js:235
  I13: "suppliers", // fixtures.js:235
  P01: "pharmacy", // fixtures.js:235
  P04: "pharmacy", // fixtures.js:235
  P07: "followups", // fixtures.js:235
  C01: "tickets", // fixtures.js:235
  C06: "campaigns", // fixtures.js:235
  C10: "issues", // fixtures.js:235
  Q01: "recalls", // fixtures.js:235
  D05: "versions", // fixtures.js:235
  N01: "sources", // fixtures.js:235
  N04: "sync", // fixtures.js:235
  N07: "definitions", // fixtures.js:235
  T01: "tools", // fixtures.js:235
  F01: "workflows", // fixtures.js:235
  S01: "skills", // fixtures.js:235
  V02: "traces", // fixtures.js:235
  V03: "alerts", // fixtures.js:235
  J01: "evaluations", // fixtures.js:235
  U02: "usage", // fixtures.js:235
  U03: "employeeUsage", // fixtures.js:235
  G01: "employees", // fixtures.js:235
  G02: "employees", // fixtures.js:235
  G06: "credentials", // fixtures.js:235
  Z01: "devices", // fixtures.js:235
  L04: "notifications", // fixtures.js:235
  Y14: "tasks", // fixtures.js:235
};

/**
 * 数据集列定义，逐项来源 fixtures.js 的 DEMO.datasets 表头。
 * `tasks` 是 dataset() 为 W01、R01、Y14 内联生成的表头（app.js:51）。
 */
export const LIST_COLUMNS: Record<string, TableColumn[]> = {
  plans: [
    { header: "计划名称" },
    { header: "执行时间" },
    { header: "范围" },
    { header: "预算" },
    { header: "状态" },
  ], // fixtures.js:49
  memories: [
    { header: "记忆内容" },
    { header: "用途" },
    { header: "来源" },
    { header: "有效期" },
    { header: "状态" },
  ], // fixtures.js:50
  files: [
    { header: "成果名称" },
    { header: "格式" },
    { header: "来源任务" },
    { header: "版本" },
    { header: "交付状态" },
  ], // fixtures.js:51
  scenes: [
    { header: "业务场景" },
    { header: "业务域" },
    { header: "负责人" },
    { header: "就绪评分" },
    { header: "状态" },
  ], // fixtures.js:52
  evidence: [
    { header: "证据名称" },
    { header: "来源" },
    { header: "版本" },
    { header: "核查日期" },
    { header: "状态" },
  ], // fixtures.js:53
  acceptance: [
    { header: "验收项目" },
    { header: "范围" },
    { header: "负责人" },
    { header: "任务数量" },
    { header: "状态" },
  ], // fixtures.js:54
  adoption: [
    { header: "业务任务" },
    { header: "采用方式" },
    { header: "接收人" },
    { header: "节省时间" },
    { header: "状态" },
  ], // fixtures.js:55
  courses: [
    { header: "课程名称" },
    { header: "岗位" },
    { header: "章节" },
    { header: "学习进度" },
    { header: "状态" },
  ], // fixtures.js:56
  fulfillment: [
    { header: "履约单号" },
    { header: "发出仓库" },
    { header: "接收门店" },
    { header: "发运 / 实收" },
    { header: "状态" },
  ], // fixtures.js:57
  suppliers: [
    { header: "供应商" },
    { header: "档案编号" },
    { header: "资料数量" },
    { header: "资质有效期" },
    { header: "状态" },
  ], // fixtures.js:58
  pharmacy: [
    { header: "资料 / 服务对象" },
    { header: "业务编号" },
    { header: "用途" },
    { header: "责任药师" },
    { header: "状态" },
  ], // fixtures.js:59
  followups: [
    { header: "服务编号" },
    { header: "服务对象" },
    { header: "授权范围" },
    { header: "负责人" },
    { header: "状态" },
  ], // fixtures.js:60
  tickets: [
    { header: "工单编号" },
    { header: "问题" },
    { header: "会员" },
    { header: "责任人" },
    { header: "状态" },
  ], // fixtures.js:61
  campaigns: [
    { header: "活动名称" },
    { header: "渠道" },
    { header: "可触达人数" },
    { header: "计划日期" },
    { header: "状态" },
  ], // fixtures.js:62
  issues: [
    { header: "事项" },
    { header: "优先级" },
    { header: "责任岗位" },
    { header: "截止时间" },
    { header: "状态" },
  ], // fixtures.js:63
  recalls: [
    { header: "通知编号" },
    { header: "商品" },
    { header: "批次" },
    { header: "涉及门店" },
    { header: "状态" },
  ], // fixtures.js:64
  versions: [
    { header: "配置版本" },
    { header: "环境" },
    { header: "发布人" },
    { header: "发布日期" },
    { header: "状态" },
  ], // fixtures.js:65
  sources: [
    { header: "数据来源" },
    { header: "类型" },
    { header: "负责人" },
    { header: "最后更新" },
    { header: "状态" },
  ], // fixtures.js:66
  sync: [
    { header: "同步批次" },
    { header: "数据来源" },
    { header: "源记录 / 已接收" },
    { header: "检查点" },
    { header: "状态" },
  ], // fixtures.js:67
  definitions: [
    { header: "指标 / 对象" },
    { header: "标识" },
    { header: "单位" },
    { header: "负责人" },
    { header: "版本" },
  ], // fixtures.js:68
  tools: [
    { header: "工具名称" },
    { header: "协议" },
    { header: "来源系统" },
    { header: "权限" },
    { header: "状态" },
  ], // fixtures.js:69
  workflows: [
    { header: "流程名称" },
    { header: "版本" },
    { header: "负责人" },
    { header: "最近运行" },
    { header: "状态" },
  ], // fixtures.js:70
  skills: [
    { header: "岗位资产" },
    { header: "类型" },
    { header: "负责人" },
    { header: "版本" },
    { header: "状态" },
  ], // fixtures.js:71
  traces: [
    { header: "Trace" },
    { header: "关联任务" },
    { header: "服务" },
    { header: "耗时" },
    { header: "状态" },
  ], // fixtures.js:72
  alerts: [
    { header: "告警" },
    { header: "级别" },
    { header: "影响范围" },
    { header: "负责人" },
    { header: "状态" },
  ], // fixtures.js:73
  evaluations: [
    { header: "评估集" },
    { header: "配置版本" },
    { header: "样本数量" },
    { header: "通过率" },
    { header: "状态" },
  ], // fixtures.js:74
  usage: [
    { header: "应用" },
    { header: "输入 Token" },
    { header: "输出 Token" },
    { header: "缓存 Token" },
    { header: "确认费用" },
  ], // fixtures.js:75
  employees: [
    { header: "员工" },
    { header: "员工编号" },
    { header: "组织" },
    { header: "岗位" },
    { header: "状态" },
  ], // fixtures.js:76
  credentials: [
    { header: "凭证引用" },
    { header: "环境" },
    { header: "绑定服务" },
    { header: "最近轮换" },
    { header: "状态" },
  ], // fixtures.js:77
  devices: [
    { header: "终端" },
    { header: "员工" },
    { header: "系统" },
    { header: "客户端版本" },
    { header: "状态" },
  ], // fixtures.js:78
  notifications: [
    { header: "通知内容" },
    { header: "关联对象" },
    { header: "时间" },
    { header: "接收人" },
    { header: "状态" },
  ], // fixtures.js:79
  planRuns: [
    { header: "计划名称" },
    { header: "触发时间" },
    { header: "关联任务" },
    { header: "运行结果" },
    { header: "业务结果" },
    { header: "费用" },
  ], // fixtures.js:233
  employeeUsage: [
    { header: "员工" },
    { header: "发生时组织" },
    { header: "成本中心" },
    { header: "应用" },
    { header: "确认费用" },
    { header: "状态" },
  ], // fixtures.js:234
  tasks: [
    { header: "任务" },
    { header: "业务域" },
    { header: "责任人" },
    { header: "运行状态" },
    { header: "更新时间" },
    { header: "费用" },
  ], // app.js:51
};

/** 按页面取列表列定义，页面没有登记数据集时返回 undefined。 */
export function listColumns(screenId: string): TableColumn[] | undefined {
  const dataset = LIST_DATA[screenId];
  return dataset ? LIST_COLUMNS[dataset] : undefined;
}

/** 默认每页条数，来源 app.js:2 的 pageSize=8。 */
export const DEFAULT_PAGE_SIZE = 8;

/** 每页条数选项，来源 app.js:59 的 [8,16,32]。 */
export const PAGE_SIZE_OPTIONS = [8, 16, 32] as const;

/** 筛选的默认取值，来源 app.js:65 的“全部”。 */
export const ALL_FILTER = "全部";

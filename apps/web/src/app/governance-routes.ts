import type { Workbench } from "../shell/navigation";

const harness = { developer: "J01", governance: "J01" };
const ontology = { developer: "N07", governance: "G01" };
const plugins = { developer: "T01", governance: "T14" };

export const governanceRoutes: Readonly<Record<string, {
  label: string;
  parents: Partial<Record<Workbench, string>>;
}>> = {
  J09: { label: "运行配置与灰度", parents: harness },
  J10: { label: "拦截规则与审计", parents: harness },
  J11: { label: "隔离沙箱台账", parents: harness },
  J12: { label: "执行轨迹与回放", parents: harness },
  J13: { label: "评估与样本审核", parents: harness },
  N17: { label: "对象与本体包", parents: ontology },
  N18: { label: "数据访问权限", parents: ontology },
  N19: { label: "数据依赖与变更影响", parents: ontology },
  N20: { label: "业务提案审批与回执", parents: { employee: "W01", governance: "G01" } },
  T15: { label: "私有插件市场", parents: { ...plugins, employee: "A01" } },
  T16: { label: "打包签名与安全扫描", parents: plugins },
  T17: { label: "安装范围与紧急停用", parents: plugins },
  T18: { label: "MCP 能力变更审核", parents: plugins },
  T19: { label: "委托凭据与运行观测", parents: plugins },
};

export function governanceNav(id: string, workbench: Workbench) {
  const route = governanceRoutes[id];
  const parent = route ? route.parents[workbench] : id;
  if (!parent) return [];
  return Object.entries(governanceRoutes)
    .filter(([key, entry]) => entry.parents[workbench] === parent ||
      (key === "N17" && parent === "N01" && workbench === "developer"))
    .map(([key, entry]) => ({ id: key, label: entry.label }));
}

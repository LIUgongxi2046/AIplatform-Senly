import { screenById, screens } from "../app/catalog";
import {evaluationOrigin, evaluationPage, modelTabs, projectPage} from "../app/routes";
import { governanceRoutes } from "../app/governance-routes";

export type Workbench = "employee" | "developer" | "governance";

export interface NavEntry {
  id: string;
  label: string;
  query?: string;
  active?: boolean;
}

const GROUPS: Record<Workbench, [string, [string, string][]][]> = {
  employee: [
    [
      "工作入口",
      [
        ["H01", "业务工作台"],
        ["A01", "智能体中心"],
      ],
    ],
    [
      "业务协作",
      [
        ["K01", "知识空间"],
        ["B01", "我的需求"],
        ["T15", "插件市场"],
        ["N20", "提案审批"],
      ],
    ],
  ],
  developer: [
    [
      "工作入口",
      [
        ["H01", "开发工作台"],
        ["A01", "智能体中心"],
      ],
    ],
    [
      "开发与知识",
      [
        ["D01", "开发项目"],
        ["F01", "工作流资产"],
        ["S01", "Skills 资产"],
        ["K01", "知识空间"],
        ["T01", "工具与 MCP"],
        ["T11", "接口中心"],
      ],
    ],
    [
      "数据与模型",
      [
        ["N01", "数据接入"],
        ["M01", "模型服务"],
      ],
    ],
    [
      "质量与运行",
      [
        ["J01", "测试与评估"],
        ["R01", "运行记录"],
        ["V01", "运行观测"],
      ],
    ],
    [
      "AI 治理",
      [
        ["J09", "Harness 治理"],
        ["N17", "企业本体治理"],
        ["T15", "插件与 MCP 网关"],
      ],
    ],
  ],
  governance: [
    ["工作入口", [["H01", "管理工作台"]]],
    [
      "运营与使用",
      [
        ["A01", "智能体中心"],
        ["B01", "需求管理"],
        ["B28", "场景建设"],
        ["U08", "员工使用排名"],
        ["U01", "费用与预算"],
        ["Y22", "HeySenly 记录"],
      ],
    ],
    [
      "质量与运行",
      [
        ["J01", "测试与评估"],
        ["R01", "运行记录"],
        ["V01", "运行观测"],
      ],
    ],
    [
      "企业治理",
      [
        ["K20", "企业知识审核"],
        ["M12", "模型调用授权"],
        ["T14", "接口访问授权"],
        ["G01", "组织与权限"],
        ["Z01", "终端管理"],
        ["X01", "平台设置"],
      ],
    ],
    [
      "AI 治理",
      [
        ["J09", "Harness 治理"],
        ["N17", "企业本体治理"],
        ["T15", "插件与 MCP 网关"],
      ],
    ],
  ],
};

const GOVERNANCE_ONLY = new Set([
  "Y22",
  "Y23",
  "K20",
  "K21",
  "U08",
  "U09",
  "H03",
]);

const EMPLOYEE_ALLOWED = new Set([
  "K01",
  "K15",
  "K16",
  "K17",
  "K18",
  "K19",
  "B01",
  "B02",
  "B26",
  "B27",
  "B19",
  "B20",
  "B21",
  "B22",
  "B23",
  "B24",
  "R02",
  "R03",
  "R04",
  "R05",
  "R06",
  "U04",
  "L03",
  "L04",
  "L05",
  "L06",
  "X02",
  "X03",
  "X04",
]);

export function discoverable(id: string, who: Workbench): boolean {
  if (governanceRoutes[id]) return governanceRoutes[id].parents[who] !== undefined;
  if (["L02", "M09", "M10", "M11"].includes(id)) return false;
  if (GOVERNANCE_ONLY.has(id)) return who === "governance";
  if (id === "H02") return who !== "developer";
  if (who === "employee") {
    return (
      /^[HWAOEIPCQ]/.test(id) ||
      /^Y(0[1-9]|1\d|20|21)$/.test(id) ||
      EMPLOYEE_ALLOWED.has(id)
    );
  }
  if (who === "developer") {
    return (
      !/^[GZ]/.test(id) &&
      (!/^K/.test(id) ||
        ["K01", "K10", "K13", "K15", "K16", "K17", "K18", "K19"].includes(
          id,
        )) &&
      (!/^B/.test(id) || ["B01", "B02", "B26", "B27"].includes(id))
    );
  }
  return !/^D/.test(id) || ["D01", "D04", "D05"].includes(id);
}

export function groups(who: Workbench): [string, NavEntry[]][] {
  return GROUPS[who].map(([label, ids]) => [
    label,
    ids
      .filter(([id]) => screenById.has(id))
      .map(([id, label]) => ({ id, label })),
  ]);
}

function rootOf(id: string): string {
  const seen = new Set<string>();
  let page = screenById.get(id);
  while (page?.parent && screenById.has(page.parent)) {
    if (seen.has(page.screen_id)) break;
    seen.add(page.screen_id);
    page = screenById.get(page.parent);
  }
  return page?.screen_id ?? "H01";
}

export function activeNav(id: string, who: Workbench, params?: URLSearchParams): string {
  if (governanceRoutes[id]) {
    if (/^J/.test(id)) return "J09";
    if (/^N/.test(id)) return who === "employee" ? "N20" : "N17";
    if (/^T/.test(id)) return "T15";
  }
  if (params?.get("project") && projectPage(id))
    return evaluationPage(id) && evaluationOrigin(params) === "J01" ? "J01" : "D01";
  if (who === "governance" && /^M/.test(id)) return "M12";
  if (who === "governance" && ["T05", "T06", "T10", "T12", "T13", "T14"].includes(id)) return "T14";
  if (["T05", "T10"].includes(id)) return "T11";
  if (/^H/.test(id)) return "H01";
  if (who === "employee" && (/^R0[2-6]$/.test(id) || id === "U04"))
    return "H01";
  if (["Y22", "Y23"].includes(id)) return "Y22";
  if (/^W/.test(id) && who === "employee") return "H01";
  if (["R05","R06"].includes(id) && who !== "employee") return params?.get("from") === "R01" ? "R01" : "V01";
  if (id === "R09") return "R01";
  if (/^R/.test(id)) return who === "employee" ? "H01" : "R01";
  if (/^K/.test(id)) {
    return who === "governance" || ["K20", "K21"].includes(id) ? "K20" : "K01";
  }
  if (["U08", "U09"].includes(id)) return "U08";
  if (/^B(19|2[0-4])$/.test(id)) return "A01";
  if (/^[OEIPCQ]/.test(id)) return "A01";
  return rootOf(id);
}

const SECONDARY: Record<string, NavEntry[]> = {
  B01: [
    { id: "B01", label: "我的需求" },
    { id: "B02", label: "提交需求" },
    { id: "B26", label: "待我验收" },
  ],
  B28: [
    { id: "B28", label: "场景建设" },
    { id: "B03", label: "场景概览" },
    { id: "B04", label: "证据资料" },
    { id: "B05", label: "建设评审" },
    { id: "B06", label: "建设计划" },
    { id: "B07", label: "用例诊断" },
    { id: "B08", label: "责任与资源" },
    { id: "B09", label: "就绪评审" },
    { id: "B11", label: "独立验收" },
    { id: "B15", label: "业务价值" },
  ],
  V01: [
    { id: "V01", label: "运行总览" },
    { id: "V02", label: "执行链路" },
    { id: "V03", label: "告警中心" },
  ],
  U01: [
    { id: "U01", label: "费用总览" },
    { id: "U02", label: "按智能体" },
    { id: "U03", label: "按员工" },
    { id: "U05", label: "预算控制" },
    { id: "U06", label: "账单核对" },
    { id: "U07", label: "计量更正与复核" },
  ],
  G01: [
    { id: "G01", label: "权限总览" },
    { id: "G02", label: "成员与组织" },
    { id: "G04", label: "角色" },
    { id: "G05", label: "服务身份" },
    { id: "G08", label: "工作空间" },
  ],
  Z01: [
    { id: "Z01", label: "终端列表" },
    { id: "Z08", label: "兼容能力" },
    { id: "Z03", label: "安装与更新" },
  ],
  X01: [
    { id: "X01", label: "平台设置" },
    { id: "X02", label: "个人偏好" },
    { id: "X03", label: "帮助与反馈" },
  ],
};

export function secondary(
  id: string,
  who: Workbench,
  params?: URLSearchParams,
): NavEntry[] {
  if (who === "employee" && /^R0[2-6]$/.test(id)) {
    return [
      { id: "H01", label: "工作概览" },
      { id: "W01", label: "我的任务", active: true },
      { id: "W06", label: "工作计划" },
      { id: "W12", label: "成果文件" },
      { id: "W10", label: "个人记忆" },
    ];
  }
  if (who === "employee" && /^W0[1-9]$|^W1[0-4]$/.test(id)) {
    return ["H01", "W01", "W06", "W12", "W10", "W14"].map((key) => ({
      id: key,
      label: screenById.get(key)?.page_name ?? key,
    }));
  }
  if (/^H0[12]$/.test(id)) {
    return ["H01", "H02"].map((key) => ({
      id: key,
      label: screenById.get(key)?.page_name ?? key,
    }));
  }
  if (/^Q0[1-4]$/.test(id)) {
    return ["Q01", "Q02", "Q03", "Q04"].map((key) => ({
      id: key,
      label: screenById.get(key)?.page_name ?? key,
    }));
  }
  if (/^I1[6-8]$/.test(id)) {
    return ["I01", "I10", "I13", "I16", "I17", "I18"].map((key) => ({
      id: key,
      label: screenById.get(key)?.page_name ?? key,
    }));
  }
  if (/^I/.test(id)) {
    return ["I01", "I10", "I13", "I16"].map((key) => ({
      id: key,
      label: screenById.get(key)?.page_name ?? key,
    }));
  }
  if (/^C0[6-9]$/.test(id)) {
    return ["C01", "C06", "C07", "C08", "C09", "C10"].map((key) => ({
      id: key,
      label: screenById.get(key)?.page_name ?? key,
    }));
  }
  if (/^C/.test(id)) {
    return ["C01", "C06", "C10"].map((key) => ({
      id: key,
      label: screenById.get(key)?.page_name ?? key,
    }));
  }
  if (/^(P0[7-9]|P10)$/.test(id)) {
    return ["P01", "P07", "P08", "P09", "P10"].map((key) => ({
      id: key,
      label: screenById.get(key)?.page_name ?? key,
    }));
  }
  if (/^P/.test(id)) {
    return [
      { id: "P01", label: "药事台账" },
      { id: "P04", label: "处方上传提取" },
      { id: "P05", label: "药师专业复核" },
      { id: "P06", label: "复核归档结果" },
    ];
  }
  if (/^O/.test(id)) {
    return ["O01", "O02"].map((key) => ({
      id: key,
      label: screenById.get(key)?.page_name ?? key,
    }));
  }
  if (/^M/.test(id)) return modelTabs(id, params);
  if (
    /^Y/.test(id) ||
    ["H02", "H03", "W02", "W03", "U08", "U09"].includes(id)
  ) {
    return [];
  }
  const root = activeNav(id, who, params);
  return SECONDARY[root] ?? [];
}

export function crumbs(
  id: string,
  who: Workbench,
  params?: URLSearchParams,
): { id: string; label: string }[] {
  if (id === "H01") return [];
  const home = { id: "H01", label: roleName(who) };
  const parent = governanceRoutes[id]?.parents[who];
  if (parent) return [...crumbs(parent, who),
    { id, label: screenById.get(id)!.page_name }];
  if (params?.get("project") && projectPage(id) && activeNav(id, who, params) === "D01") {
    const ids = ["D01","D02"];
    if (evaluationPage(id) && id !== "J01") ids.push("J01");
    else if (/^F/.test(id) && id !== "F02") ids.push("F02");
    else if (["D06","D15"].includes(id)) ids.push(id === "D06" ? "D05" : "D07");
    if (id !== "D02") ids.push(id);
    return [home, ...ids.map(key => ({id:key,label:key==="J01"?"项目评估":screenById.get(key)!.page_name}))];
  }
  if (id === "R02" && who === "employee") {
    return [home, { id: "W01", label: "我的任务" }, { id, label: "任务详情" }];
  }
  const chain: { id: string; label: string }[] = [];
  const seen = new Set<string>();
  let page = screenById.get(id);
  while (page && page.screen_id !== "H01" && !seen.has(page.screen_id)) {
    seen.add(page.screen_id);
    chain.unshift({ id: page.screen_id, label: page.page_name });
    page = page.parent ? screenById.get(page.parent) : undefined;
  }
  return [home, ...chain];
}

export function roleName(who: Workbench): string {
  if (who === "developer") return "开发工作台";
  if (who === "governance") return "管理工作台";
  return "业务工作台";
}

export function descendantCount(id: string): number {
  return screens.filter((screen) => screen.parent === id).length;
}

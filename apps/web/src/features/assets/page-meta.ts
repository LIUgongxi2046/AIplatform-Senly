export interface PageMeta {
  screen_id: string;
  page_name: string;
  module: string;
  checked_role: string;
}

export const pages: Record<string, PageMeta> = {
  S01: {
    screen_id: "S01",
    page_name: "Skills 资产",
    module: "Skills 资产",
    checked_role: "developer",
  },
  S02: {
    screen_id: "S02",
    page_name: "Skill 详情",
    module: "Skills 资产",
    checked_role: "developer",
  },
  S03: {
    screen_id: "S03",
    page_name: "上下文配置",
    module: "Skills 资产",
    checked_role: "developer",
  },
  S04: {
    screen_id: "S04",
    page_name: "Skill依赖校验",
    module: "Skills 资产",
    checked_role: "developer",
  },
  S05: {
    screen_id: "S05",
    page_name: "交付模板",
    module: "Skills 资产",
    checked_role: "developer",
  },
  S06: {
    screen_id: "S06",
    page_name: "资产导入与导出",
    module: "Skills 资产",
    checked_role: "developer",
  },
  W12: {
    screen_id: "W12",
    page_name: "成果文件",
    module: "工作空间",
    checked_role: "employee",
  },
  W13: {
    screen_id: "W13",
    page_name: "成果复核与交付",
    module: "工作空间",
    checked_role: "employee",
  },
};

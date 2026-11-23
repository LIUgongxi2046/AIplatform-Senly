import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { SkillView } from "@senly/contracts/assets";
import type { ScreenDefinition, SectionItem, TableRow } from "../../components/screen";
import { ListScreen } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { pages } from "./page-meta";
import type { ScreenProps } from "../../app/SenlyApplication";
import { listSkills } from "./api";
import { label } from "./labels";

const page = pages.S01;
if (!page) throw new Error("页面目录缺少S01");

const screen: ScreenDefinition = {
  screen_id: "S01",
  title: page.page_name,
  module: page.module,
  layout: "list",
  fields: [],
  sections: [{ id: "S01", label: "Skills 资产" }],
  primary_action: "新建 Skill",
  role: page.checked_role,
};

const columns = [
  { header: "资产名称" },
  { header: "用途" },
  { header: "负责人" },
  { header: "版本" },
  { header: "状态", pill: true },
];

export default function SkillDirectoryPage({ api, context }: ScreenProps) {
  const navigate = useNavigate();
  const [filter, setFilter] = useState("全部");
  const [query, setQuery] = useState("");
  const [pageNumber, setPageNumber] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const skills = useQuery({
    queryKey: resourceKey(context, "skills", { filter, query }),
    queryFn: ({ signal }) =>
      listSkills(
        api,
        {
          ...(filter === "全部"
            ? {}
            : {
                status:
                  filter === "已发布"
                    ? "Published"
                    : filter === "草稿"
                      ? "Draft"
                      : filter === "待审核"
                        ? "ReviewPending"
                        : "Disabled",
              }),
          ...(query.length > 0 ? { q: query } : {}),
          limit: 100,
        },
        signal,
      ),
  });
  const rows: TableRow[] = useMemo(
    () =>
      (skills.data?.items ?? []).map((skill: SkillView) => ({
        cells: [
          skill.name,
          skill.definition.purpose,
          skill.owner_id,
          "v" + skill.revision,
          label(skill.status),
        ],
        record: skill,
        target: "S02",
      })),
    [skills.data],
  );
  const start = (pageNumber - 1) * pageSize;
  return (
    <>
      {skills.isPending && <StatusPanel state="loading" />}
      {skills.isError && <ErrorPanel error={skills.error} />}
      {skills.data && (
        <ListScreen
          screen={screen}
          metrics={[
            { label: "全部 Skill", value: String(skills.data.items.length) },
            {
              label: "已发布",
              value: String(
                skills.data.items.filter((item) => item.status === "Published")
                  .length,
              ),
            },
            {
              label: "草稿",
              value: String(
                skills.data.items.filter((item) => item.status === "Draft").length,
              ),
            },
          ]}
          actions={
            <Link className="button primary" to="/S02">
              新建 Skill
            </Link>
          }
          toolbar={{
            statuses: ["已发布", "草稿", "待审核", "已停用"],
            activeStatus: filter,
            onStatusChange: (value) => {
              setFilter(value);
              setPageNumber(1);
            },
            query,
            onQueryChange: (value) => {
              setQuery(value);
              setPageNumber(1);
            },
            onExport: () => navigate("/S06"),
            searchPlaceholder: "搜索技能资产",
          }}
          table={{
            columns,
            rows: rows.slice(start, start + pageSize),
            target: "S02",
            onOpen: (row) => {
              const record = row.record as SkillView;
              navigate(
                `/S02?skill=${encodeURIComponent(record.skill_id)}&version=${encodeURIComponent(record.revision)}`,
              );
            },
          }}
          pagination={{
            total: rows.length,
            page: pageNumber,
            pageSize,
            onPageChange: setPageNumber,
            onPageSizeChange: (size) => {
              setPageSize(size);
              setPageNumber(1);
            },
          }}
          empty={{
            description: "调整筛选条件或新建 Skill 后重试",
            onClear: () => {
              setFilter("全部");
              setQuery("");
            },
          }}
        />
      )}
    </>
  );
}

export const sections: SectionItem[] = screen.sections;

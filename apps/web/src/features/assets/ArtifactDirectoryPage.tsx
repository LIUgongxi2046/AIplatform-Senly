import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ArtifactView } from "@senly/contracts/assets";
import type { ScreenDefinition, TableRow } from "../../components/screen";
import { ListScreen } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { pages } from "./page-meta";
import type { ScreenProps } from "../../app/SenlyApplication";
import { listArtifacts } from "./api";
import { label, shortId } from "./labels";

const page = pages.W12;
if (!page) throw new Error("页面目录缺少W12");

const screen: ScreenDefinition = {
  screen_id: "W12",
  title: page.page_name,
  module: page.module,
  layout: "list",
  fields: [],
  sections: [{ id: "W12", label: "成果文件" }],
  primary_action: "查看成果",
  role: page.checked_role,
};

const columns = [
  { header: "成果名称" },
  { header: "版本" },
  { header: "来源任务" },
  { header: "责任人" },
  { header: "交付状态", pill: true },
];

export default function ArtifactDirectoryPage({ api, context }: ScreenProps) {
  const navigate = useNavigate();
  const [filter, setFilter] = useState("全部");
  const [query, setQuery] = useState("");
  const [pageNumber, setPageNumber] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const artifacts = useQuery({
    queryKey: resourceKey(context, "artifacts", { filter, query }),
    queryFn: ({ signal }) =>
      listArtifacts(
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
      (artifacts.data?.items ?? []).map((artifact: ArtifactView) => ({
        cells: [
          artifact.purpose,
          "v" + artifact.artifact_version,
          shortId(artifact.source_run_id),
          artifact.owner_id,
          label(artifact.status),
        ],
        record: artifact,
        target: "W13",
      })),
    [artifacts.data],
  );
  const start = (pageNumber - 1) * pageSize;
  return (
    <>
      {artifacts.isPending && <StatusPanel state="loading" />}
      {artifacts.isError && <ErrorPanel error={artifacts.error} />}
      {artifacts.data && (
        <ListScreen
          screen={screen}
          metrics={[
            { label: "全部成果", value: String(artifacts.data.items.length) },
            {
              label: "已交付",
              value: String(
                artifacts.data.items.filter((item) => item.status === "Published")
                  .length,
              ),
            },
            {
              label: "草稿",
              value: String(
                artifacts.data.items.filter((item) => item.status === "Draft").length,
              ),
            },
          ]}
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
            searchPlaceholder: "搜索成果名称",
          }}
          table={{
            columns,
            rows: rows.slice(start, start + pageSize),
            target: "W13",
            onOpen: (row) => {
              const record = row.record as ArtifactView;
              navigate(
                `/W13?artifact=${encodeURIComponent(record.artifact_id)}&version=${encodeURIComponent(record.artifact_version)}`,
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
            description: "当前范围没有成果文件",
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

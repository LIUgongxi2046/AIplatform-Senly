import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ListScreen,
  type ScreenDefinition,
  type TableRow,
} from "../../components/screen";
import { listSources } from "./api";
import {
  ALL,
  SOURCE_STATUS_OPTIONS,
  exportCsv,
  formatTime,
  StateView,
  statusCode,
} from "./support";

const screen: ScreenDefinition = {
  screen_id: "N01",
  title: "数据接入",
  module: "数据接入",
  layout: "list",
  fields: [],
  sections: [
    { id: "N02", label: "连接配置", href: "#N02" },
    { id: "N03", label: "质量规则", href: "#N03" },
    { id: "N04", label: "同步批次", href: "#N04" },
    { id: "N07", label: "指标与对象", href: "#N07" },
    { id: "N12", label: "依赖总览", href: "#N12" },
    { id: "N15", label: "应用数据库", href: "#N15" },
  ],
  primary_action: "创建连接",
  role: "数据人员",
};

const columns = [
  { header: "来源" },
  { header: "连接 / 更新" },
  { header: "数据规范" },
  { header: "授权与责任人" },
  { header: "最新批次" },
  { header: "状态" },
];

export function SourceListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [status, setStatus] = useState(ALL);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const pageQuery = useQuery({
    queryKey: resourceKey(context, "data-sources", {
      status,
      query,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listSources(
        api,
        {
          status: statusCode(SOURCE_STATUS_OPTIONS, status),
          query,
          cursor: page === 1 ? undefined : String((page - 1) * pageSize),
          limit: pageSize,
        },
        signal,
      ),
  });
  if (pageQuery.isPending)
    return <StateView pending error={null}>{null}</StateView>;
  if (pageQuery.error)
    return (
      <StateView pending={false} error={pageQuery.error}>
        {null}
      </StateView>
    );
  const data = pageQuery.data;
  const rows: TableRow[] = data.items.map((item) => ({
    cells: [
      item.name,
      `${item.kind_label} · ${formatTime(item.updated_at)}`,
      item.schema_version,
      `${item.license} · ${item.owner_name}`,
      item.last_batch_id ?? "尚未同步",
      item.status_label,
    ],
    record: { source_id: item.source_id, name: item.name },
  }));
  const open = (row: TableRow) => {
    const record = row.record as { source_id: string } | undefined;
    if (!record) return;
    navigate(`/N02?source=${encodeURIComponent(record.source_id)}`);
  };
  return (
    <ListScreen
      screen={screen}
      primaryHref="#N02"
      sections={screen.sections}
      currentSection="N01"
      toolbar={{
        statuses: SOURCE_STATUS_OPTIONS.map((option) => option.label),
        activeStatus: status,
        onStatusChange: (value) => {
          setStatus(value);
          setPage(1);
        },
        query,
        onQueryChange: (value) => {
          setQuery(value);
          setPage(1);
        },
        onExport: () =>
          exportCsv("数据接入", [
            columns.map((column) => column.header),
            ...rows.map((row) => row.cells.map(String)),
          ]),
        searchPlaceholder: "搜索来源、系统、负责人或连接类型",
      }}
      table={{
        columns,
        rows,
        target: "N02",
        onOpen: open,
      }}
      pagination={{
        total: data.total,
        page,
        pageSize,
        onPageChange: setPage,
        onPageSizeChange: (size) => {
          setPageSize(size);
          setPage(1);
        },
      }}
      empty={{
        title: "没有找到数据来源",
        onClear: () => {
          setStatus(ALL);
          setQuery("");
          setPage(1);
        },
      }}
    />
  );
}

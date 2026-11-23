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
import { listBatches } from "./api";
import {
  ALL,
  BATCH_STATUS_OPTIONS,
  exportCsv,
  formatTime,
  StateView,
  statusCode,
} from "./support";

const screen: ScreenDefinition = {
  screen_id: "N04",
  title: "同步记录",
  module: "数据接入",
  layout: "list",
  fields: [],
  sections: [
    { id: "N01", label: "数据源", href: "#N01" },
    { id: "N04", label: "同步批次", href: "#N04" },
    { id: "N07", label: "指标与对象", href: "#N07" },
    { id: "N12", label: "依赖总览", href: "#N12" },
    { id: "N15", label: "应用数据库", href: "#N15" },
  ],
  primary_action: "查看批次",
  role: "数据人员",
};

const columns = [
  { header: "批次 / 来源" },
  { header: "方式" },
  { header: "读取 / 接收" },
  { header: "隔离 / 去重" },
  { header: "完成时间" },
  { header: "状态" },
];

export function SyncBatchListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [status, setStatus] = useState(ALL);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const pageQuery = useQuery({
    queryKey: resourceKey(context, "data-batches", {
      status,
      query,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listBatches(
        api,
        {
          status: statusCode(BATCH_STATUS_OPTIONS, status),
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
      `${item.batch_id} · ${item.source_name}`,
      item.mode,
      `${item.read} / ${item.accepted}`,
      `${item.quarantined} / ${item.deduplicated}`,
      formatTime(item.finished_at),
      item.status_label,
    ],
    record: { batch_id: item.batch_id },
  }));
  const open = (row: TableRow) => {
    const record = row.record as { batch_id: string } | undefined;
    if (!record) return;
    navigate(`/N05?batch=${encodeURIComponent(record.batch_id)}`);
  };
  return (
    <ListScreen
      screen={screen}
      primaryHref="#N05"
      sections={screen.sections}
      currentSection="N04"
      toolbar={{
        statuses: BATCH_STATUS_OPTIONS.map((option) => option.label),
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
          exportCsv("同步记录", [
            columns.map((column) => column.header),
            ...rows.map((row) => row.cells.map(String)),
          ]),
        searchPlaceholder: "搜索批次、来源或异常原因",
      }}
      table={{
        columns,
        rows,
        target: "N05",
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
        title: "没有找到同步批次",
        onClear: () => {
          setStatus(ALL);
          setQuery("");
          setPage(1);
        },
      }}
    />
  );
}

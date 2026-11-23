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
import { listTasks } from "./api";
import { ALL, StateView, TASK_STATUS_OPTIONS, exportCsv } from "./support";

const screen: ScreenDefinition = {
  screen_id: "P01",
  title: "药事服务",
  module: "药事服务",
  layout: "list",
  fields: [],
  sections: [
    { id: "P01", label: "药事任务", href: "#P01" },
    { id: "P04", label: "专业资料", href: "#P04" },
    { id: "P07", label: "服务记录", href: "#P07" },
  ],
  primary_action: "查询资料",
  role: "药师",
};

const columns = [
  { header: "资料 / 服务对象" },
  { header: "业务编号" },
  { header: "用途" },
  { header: "责任药师" },
  { header: "状态" },
];

export function PharmacyServicePage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [status, setStatus] = useState(ALL);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const pageQuery = useQuery({
    queryKey: resourceKey(context, "pharmacy-tasks", {
      status,
      query,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listTasks(
        api,
        {
          status: status === ALL ? undefined : status,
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
      item.subject,
      item.task_number,
      item.purpose,
      item.pharmacist_name,
      item.status,
    ],
    record: { task_id: item.task_id, material_id: item.material_id },
  }));
  const open = (row: TableRow) => {
    const record = row.record as
      | { task_id: string; material_id: string | null }
      | undefined;
    if (!record) return;
    if (record.material_id) navigate(`/P03?material=${record.material_id}`);
    else navigate(`/P02`);
  };
  return (
    <ListScreen
      screen={screen}
      primaryHref="#P02"
      sections={screen.sections}
      currentSection="P01"
      toolbar={{
        statuses: TASK_STATUS_OPTIONS,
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
          exportCsv("药事服务", [
            columns.map((column) => column.header),
            ...rows.map((row) => row.cells.map(String)),
          ]),
        searchPlaceholder: "搜索资料对象、业务编号",
      }}
      table={{
        columns,
        rows,
        target: "P02",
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
        title: "没有找到相关药事任务",
        onClear: () => {
          setStatus(ALL);
          setQuery("");
          setPage(1);
        },
      }}
    />
  );
}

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
import { listDirectory } from "./api";
import { ALL, StateView, exportCsv } from "./support";

const screen: ScreenDefinition = {
  screen_id: "N07",
  title: "指标与对象目录",
  module: "数据接入",
  layout: "list",
  fields: [],
  sections: [
    { id: "N07", label: "指标与对象", href: "#N07" },
    { id: "N12", label: "依赖总览", href: "#N12" },
    { id: "N15", label: "应用数据库", href: "#N15" },
  ],
  primary_action: "创建定义",
  role: "数据及领域人员",
};

const columns = [
  { header: "指标 / 对象" },
  { header: "标识" },
  { header: "单位" },
  { header: "负责人" },
  { header: "版本" },
];

export function SemanticsDirectoryPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [kind, setKind] = useState(ALL);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const pageQuery = useQuery({
    queryKey: resourceKey(context, "semantics-directory", {
      kind,
      query,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listDirectory(
        api,
        {
          kind: kind === ALL ? undefined : kind === "指标" ? "metric" : "object",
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
      item.identifier,
      item.unit,
      item.owner_name,
      item.source_version,
    ],
    record: { ref: item.ref, kind: item.kind },
  }));
  const open = (row: TableRow) => {
    const record = row.record as { ref: string; kind: string } | undefined;
    if (!record) return;
    if (record.kind === "metric") navigate(`/N08?definition=${record.ref}`);
  };
  return (
    <ListScreen
      screen={screen}
      primaryHref="#N08"
      sections={screen.sections}
      currentSection="N07"
      toolbar={{
        statuses: [ALL, "指标", "对象"],
        activeStatus: kind,
        onStatusChange: (value) => {
          setKind(value);
          setPage(1);
        },
        query,
        onQueryChange: (value) => {
          setQuery(value);
          setPage(1);
        },
        onExport: () =>
          exportCsv("指标与对象目录", [
            columns.map((column) => column.header),
            ...rows.map((row) => row.cells.map(String)),
          ]),
        searchPlaceholder: "搜索名称、标识",
      }}
      table={{
        columns,
        rows,
        target: "N08",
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
        title: "没有找到相关定义",
        onClear: () => {
          setKind(ALL);
          setQuery("");
          setPage(1);
        },
      }}
    />
  );
}

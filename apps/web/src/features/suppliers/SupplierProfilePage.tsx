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
import { listProfiles } from "./api";
import { StateView, exportCsv } from "./support";

const screen: ScreenDefinition = {
  screen_id: "I13",
  title: "供应商资料",
  module: "库存供应链",
  layout: "list",
  fields: [],
  sections: [
    { id: "I01", label: "库存异常", href: "#I01" },
    { id: "I13", label: "供应商列表", href: "#I13" },
    { id: "I10", label: "履约跟进", href: "#I10" },
    { id: "I16", label: "补货建议", href: "#I16" },
  ],
  primary_action: "创建核查",
  role: "采购质量人员",
};

const columns = [
  { header: "供应商" },
  { header: "档案编号" },
  { header: "资料数量" },
  { header: "资质有效期" },
  { header: "状态" },
];

export function SupplierProfilePage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const pageQuery = useQuery({
    queryKey: resourceKey(context, "suppliers-profiles", {
      query,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listProfiles(
        api,
        {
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
      item.supplier_name,
      item.archive_number,
      String(item.material_count),
      item.qualification_expiry,
      item.status,
    ],
    record: { supplier_id: item.supplier_id, archive_number: item.archive_number },
  }));
  const open = (row: TableRow) => {
    const record = row.record as
      | { supplier_id: string; archive_number: string }
      | undefined;
    if (!record) return;
    navigate(`/I14?supplier=${encodeURIComponent(record.supplier_id)}`);
  };
  return (
    <ListScreen
      screen={screen}
      primaryHref="#I14"
      sections={screen.sections}
      currentSection="I13"
      toolbar={{
        statuses: ["全部"],
        activeStatus: "全部",
        onStatusChange: () => {},
        query,
        onQueryChange: (value) => {
          setQuery(value);
          setPage(1);
        },
        onExport: () =>
          exportCsv("供应商资料", [
            columns.map((column) => column.header),
            ...rows.map((row) => row.cells.map(String)),
          ]),
        searchPlaceholder: "搜索供应商、档案编号",
      }}
      table={{
        columns,
        rows,
        target: "I14",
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
        title: "没有找到相关供应商",
        onClear: () => {
          setQuery("");
          setPage(1);
        },
      }}
    />
  );
}

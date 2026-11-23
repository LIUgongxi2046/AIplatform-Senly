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
import { listFulfillments } from "./api";
import {
  ALL,
  FULFILLMENT_STATUS_OPTIONS,
  exportCsv,
  StateView,
  statusCode,
} from "./support";

const screen: ScreenDefinition = {
  screen_id: "I10",
  title: "履约记录",
  module: "库存供应链",
  layout: "list",
  fields: [],
  sections: [{ id: "I11", label: "履约详情", href: "#I11" }],
  primary_action: "查看履约",
  role: "供应链人员",
};

const columns = [
  { header: "履约单号" },
  { header: "商品" },
  { header: "接收门店" },
  { header: "发运 / 实收" },
  { header: "状态" },
];

export function FulfillmentListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [status, setStatus] = useState(ALL);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const pageQuery = useQuery({
    queryKey: resourceKey(context, "fulfillment-list", {
      status,
      query,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listFulfillments(
        api,
        {
          status: statusCode(FULFILLMENT_STATUS_OPTIONS, status),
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
      item.fulfillment_number,
      item.product_name,
      item.store_name,
      `${item.shipped_quantity} / ${item.received_quantity} ${item.unit}`,
      item.status_label,
    ],
    record: {
      fulfillment_id: item.fulfillment_id,
      fulfillment_number: item.fulfillment_number,
      case_id: item.case_id,
    },
  }));
  const open = (row: TableRow) => {
    const record = row.record as
      | { fulfillment_id: string; fulfillment_number: string; case_id: string | null }
      | undefined;
    if (!record) return;
    const search = new URLSearchParams({
      fulfillment: record.fulfillment_number,
    });
    if (record.case_id) search.set("case", record.case_id);
    navigate(`/I11?${search.toString()}`);
  };
  return (
    <ListScreen
      screen={screen}
      primaryHref="#I11"
      sections={screen.sections}
      currentSection="I10"
      toolbar={{
        statuses: FULFILLMENT_STATUS_OPTIONS.map((option) => option.label),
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
          exportCsv("履约记录-20261107", [
            columns.map((column) => column.header),
            ...rows.map((row) => row.cells.map(String)),
          ]),
        searchPlaceholder: "搜索履约单号、商品、门店",
      }}
      table={{
        columns,
        rows,
        target: "I11",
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
        title: "没有找到相关记录",
        onClear: () => {
          setStatus(ALL);
          setQuery("");
          setPage(1);
        },
      }}
    />
  );
}

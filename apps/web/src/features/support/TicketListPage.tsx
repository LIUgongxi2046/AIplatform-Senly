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
import { listTickets } from "./api";
import {
  ALL,
  TICKET_STATUS_OPTIONS,
  StateView,
  exportCsv,
} from "./support";

const columns = [
  { header: "工单编号" },
  { header: "问题" },
  { header: "会员" },
  { header: "责任人" },
  { header: "状态" },
];

export function TicketListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [status, setStatus] = useState(ALL);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const pageQuery = useQuery({
    queryKey: resourceKey(context, "support-ticket-list", {
      status,
      query,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listTickets(
        api,
        {
          status:
            status === ALL
              ? undefined
              : TICKET_STATUS_OPTIONS.find((item) => item.label === status)
                  ?.value,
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
      item.ticket_number,
      item.subject,
      item.member_name,
      item.assignee_name,
      item.status_label,
    ],
    record: { ticket_id: item.ticket_id, ticket_number: item.ticket_number },
  }));
  const open = (row: TableRow) => {
    const record = row.record as
      | { ticket_id: string; ticket_number: string }
      | undefined;
    if (!record) return;
    navigate(`/C02?ticket=${encodeURIComponent(record.ticket_id)}`);
  };
  const screen: ScreenDefinition = {
    screen_id: "C01",
    title: "客户服务",
    module: "客户服务",
    layout: "list",
    fields: [],
    sections: [
      { id: "C01", label: "服务工单", href: "#C01" },
      { id: "C06", label: "会员触达", href: "#C06" },
      { id: "C10", label: "协作事项", href: "#C10" },
    ],
    primary_action: "打开工单",
    role: "客服人员",
  };
  return (
    <ListScreen
      screen={screen}
      primaryHref="#C02"
      sections={screen.sections}
      currentSection="C01"
      toolbar={{
        statuses: TICKET_STATUS_OPTIONS.map((item) => item.label),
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
          exportCsv("服务工单", [
            columns.map((column) => column.header),
            ...rows.map((row) => row.cells.map(String)),
          ]),
        searchPlaceholder: "搜索工单编号、问题、会员",
      }}
      table={{
        columns,
        rows,
        target: "C02",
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

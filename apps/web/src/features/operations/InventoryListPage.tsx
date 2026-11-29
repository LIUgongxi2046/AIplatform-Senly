import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ALL_FILTER,
  ListScreen,
  PrimaryAction,
  type ScreenDefinition,
  type TableRow,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import {
  inventorySummaryOf,
  listInventory,
  syncInventory,
  type InventoryException,
} from "./api";
import {
  exportCsv,
  INVENTORY_STATUS_OPTIONS,
  StateView,
  statusCode,
} from "./support";

const sections = [
  { id: "I01", label: "库存供应链", href: "#I01" },
  { id: "I02", label: "库存异常", href: "#I02" },
];

function row(item: InventoryException): TableRow {
  return {
    cells: [
      item.product_name,
      item.store_name,
      item.exception_type,
      `${item.current_stock} ${item.unit}`,
      `${item.safety_stock} ${item.unit}`,
      item.status_label,
    ],
    record: item,
    target: "I03",
  };
}

function InventoryList({
  context,
  api,
  root,
}: ScreenProps & { root: boolean }) {
  const navigate = useNavigate();
  const [status, setStatus] = useState(ALL_FILTER);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const code = status === ALL_FILTER ? undefined : statusCode(status);
  const list = useQuery({
    queryKey: resourceKey(context, "inventory-exceptions", {
      status: code,
      search,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listInventory(
        api,
        {
          status: code,
          query: search,
          cursor: page === 1 ? undefined : String((page - 1) * pageSize),
          limit: pageSize,
        },
        signal,
      ),
    placeholderData: keepPreviousData,
  });
  const summary = useQuery({
    queryKey: resourceKey(context, "inventory-summary", null),
    queryFn: ({ signal }) => inventorySummaryOf(api, signal),
    enabled: root,
  });
  const [syncMessage, setSyncMessage] = useState<string | null>(null);
  const sync = useMutation({
    mutationFn: () => syncInventory(api, new AbortController().signal),
    onSuccess: async (result) => {
      setSyncMessage(`已同步 ${result.synced} 项库存异常（${result.source_version}）`);
      await list.refetch();
      if (root) await summary.refetch();
    },
  });
  const screen: ScreenDefinition = useMemo(
    () => ({
      screen_id: root ? "I01" : "I02",
      title: root ? "库存供应链" : "库存异常",
      module: "库存供应链",
      layout: "list",
      fields: [],
      sections,
      primary_action: root ? "查看异常" : "打开异常",
      role: "供应链人员",
    }),
    [root],
  );
  if (list.isPending || (root && summary.isLoading))
    return <StateView pending error={null}>{null}</StateView>;
  if (list.error || summary.error)
    return (
      <StateView
        pending={false}
        error={list.error ?? summary.error}
      >
        {null}
      </StateView>
    );
  const items = list.data.items;
  const rows = items.map(row);
  const metrics =
    root && summary.data
      ? [
          {
            label: "待处理异常",
            value: String(summary.data.counts["待处理"] ?? 0),
            delta: `${summary.data.counts["待处理"] ?? 0} 项待处理`,
            icon: "package",
          },
          {
            label: "库存不足",
            value: String(summary.data.low_stock),
            icon: "inbox",
          },
          {
            label: "待审核建议",
            value: String(summary.data.pending_recommendations),
            icon: "file-text",
          },
          {
            label: "履约中",
            value: String(summary.data.in_fulfillment),
            icon: "shopping-bag",
          },
        ]
      : undefined;
  const clear = () => {
    setStatus(ALL_FILTER);
    setSearch("");
    setPage(1);
  };
  return (
    <>
      <ListScreen
        screen={screen}
        parent={root ? undefined : { id: "I01", label: "库存供应链" }}
        actions={
          <>
            <button
              type="button"
              className="button"
              disabled={sync.isPending}
              onClick={() => {
                setSyncMessage(null);
                sync.mutate();
              }}
            >
              {sync.isPending ? "正在同步..." : "同步库存异常"}
            </button>
            <PrimaryAction
              label={screen.primary_action}
              onClick={() => {
                const first = items[0];
                if (first) navigate(`/I03?case=${encodeURIComponent(first.case_id)}`);
              }}
            />
          </>
        }
        sections={sections}
        currentSection={screen.screen_id}
        metrics={metrics}
      toolbar={{
        statuses: [ALL_FILTER, ...INVENTORY_STATUS_OPTIONS.map((item) => item.label)],
        activeStatus: status,
        onStatusChange: (value) => {
          setStatus(value);
          setPage(1);
        },
        query: search,
        onQueryChange: (value) => {
          setSearch(value);
          setPage(1);
        },
        onExport: () =>
          exportCsv(root ? "库存供应链" : "库存异常", [
            ["商品", "门店", "异常类型", "当前库存", "安全库存", "状态"],
            ...items.map((item) => [
              item.product_name,
              item.store_name,
              item.exception_type,
              `${item.current_stock} ${item.unit}`,
              `${item.safety_stock} ${item.unit}`,
              item.status_label,
            ]),
          ]),
      }}
      table={{
        columns: [
          { header: "商品" },
          { header: "门店" },
          { header: "异常类型" },
          { header: "当前库存" },
          { header: "安全库存" },
          { header: "状态", pill: true },
        ],
        rows,
        target: "I03",
        onOpen: (selected) => {
          const record = selected.record as InventoryException | undefined;
          if (record)
            navigate(`/I03?case=${encodeURIComponent(record.case_id)}`);
        },
      }}
      pagination={{
        total: list.data.total,
        page,
        pageSize,
        pageSizes: [8, 16, 32],
        onPageChange: setPage,
        onPageSizeChange: (size) => {
          setPageSize(size);
          setPage(1);
        },
      }}
      empty={{
        title: "没有找到相关记录",
        description: "调整筛选条件后重新查询",
        onClear: clear,
      }}
    />
      {syncMessage ? (
        <p className="caption" role="status">
          {syncMessage}
        </p>
      ) : null}
      {sync.error ? <ErrorPanel error={sync.error} /> : null}
    </>
  );
}

export function InventoryPage(props: ScreenProps) {
  return <InventoryList {...props} root />;
}

export function InventoryExceptionsPage(props: ScreenProps) {
  return <InventoryList {...props} root={false} />;
}

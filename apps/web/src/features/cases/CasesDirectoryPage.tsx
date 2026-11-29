import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import type { CaseView, HandoffView } from "@senly/contracts/cases";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ALL_FILTER,
  ListScreen,
  Panel,
  RecordTable,
  type ScreenDefinition,
  type TableRow,
} from "../../components/screen";
import {
  exportCsv,
  formatTime,
  StateView,
  statusGroup,
  statusGroups,
  statusText,
  useCaseList,
  useHandoffList,
} from "./shared";

const screen: ScreenDefinition = {
  screen_id: "C10",
  title: "运营事项",
  module: "客户服务",
  layout: "list",
  fields: [],
  sections: [
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "A01", label: "智能体中心", href: "#A01" },
    { id: "C10", label: "客户服务", href: "#C10" },
  ],
  primary_action: "打开事项",
  role: "获准业务岗位",
};

function caseScreen(item: CaseView) {
  if (item.case_type === "finance_discrepancy") return "B19";
  if (item.case_type === "hr_service") return "B22";
  if (item.case_type === "legal_material") return "B23";
  return "C11";
}

function handoffRows(
  items: HandoffView[],
  titles: Map<string, string>,
): TableRow[] {
  return items.map((item) => ({
    cells: [
      item.reason,
      item.receiver_role,
      `${formatTime(item.deadline_at)} / ${statusText(item.status)}`,
      titles.get(item.case_id) ?? item.scope_ref,
    ],
    record: item,
    target: "C13",
  }));
}

export function CasesDirectoryPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [status, setStatus] = useState(ALL_FILTER);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const cases = useCaseList(api, context, { limit: 100 });
  const handoffs = useHandoffList(api, context, {});
  const allCases = cases.data?.items ?? [];
  const titles = useMemo(
    () => new Map(allCases.map((item) => [item.case_id, item.title])),
    [allCases],
  );
  const filtered = useMemo(
    () =>
      allCases.filter(
        (item) =>
          (status === ALL_FILTER || statusGroup(item.status) === status) &&
          `${item.title} ${item.owner_id} ${item.case_id} ${item.priority}`
            .toLowerCase()
            .includes(query.trim().toLowerCase()),
      ),
    [allCases, query, status],
  );
  const rows: TableRow[] = filtered.map((item) => ({
    cells: [
      item.title,
      item.priority,
      item.owner_id,
      formatTime(item.deadline_at),
      statusText(item.status),
      "打开事项",
    ],
    record: item,
    target: caseScreen(item),
  }));
  const pages = Math.max(1, Math.ceil(rows.length / pageSize));
  const current = Math.min(page, pages);
  const visible = rows.slice((current - 1) * pageSize, current * pageSize);
  const open = (row: TableRow) => {
    const record = row.record as { case_id?: string } | undefined;
    if (record?.case_id)
      navigate(`/${row.target}?case=${encodeURIComponent(record.case_id)}`);
  };
  const openHandoff = (row: TableRow) => {
    const record = row.record as HandoffView | undefined;
    if (!record) return;
    navigate(
      `/C13?handoff=${encodeURIComponent(record.handoff_id)}&case=${encodeURIComponent(record.case_id)}`,
    );
  };
  const toolbarRows: TableRow[] = [
    {
      cells: ["事项", "优先级", "责任岗位", "截止时间", "状态", "操作"],
    },
    ...rows,
  ];
  return (
    <>
      <ListScreen
        screen={screen}
        parent={{ id: "C01", label: "服务工单" }}
        sections={screen.sections}
        onPrimaryAction={() => {
          const first = filtered[0];
          if (first) navigate(`/${caseScreen(first)}?case=${encodeURIComponent(first.case_id)}`);
        }}
        toolbar={{
          statuses: statusGroups,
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
          onExport: () => exportCsv("运营事项.csv", toolbarRows),
        }}
        table={{
          columns: [
            { header: "事项" },
            { header: "优先级" },
            { header: "责任岗位" },
            { header: "截止时间" },
            { header: "状态" },
            { header: "操作" },
          ],
          rows: visible,
          target: "C11",
          onOpen: open,
        }}
        pagination={{
          total: rows.length,
          page: current,
          pageSize,
          onPageChange: setPage,
          onPageSizeChange: (size) => {
            setPageSize(size);
            setPage(1);
          },
        }}
        empty={{
          title: "没有找到相关事项",
          description: "当前筛选与授权范围没有记录",
          onClear: () => {
            setStatus(ALL_FILTER);
            setQuery("");
            setPage(1);
          },
        }}
      />
      <div className="section-space">
        <Panel title="跨部门交接与当前回执">
          <StateView
            pending={handoffs.isPending}
            error={handoffs.error}
            empty={handoffs.data?.items.length === 0}
          >
            <RecordTable
              columns={[
                { header: "交接事项" },
                { header: "接收岗位" },
                { header: "期限 / 状态" },
                { header: "相关对象" },
              ]}
              rows={handoffRows(handoffs.data?.items ?? [], titles)}
              target="C13"
              onOpen={openHandoff}
            />
          </StateView>
        </Panel>
      </div>
      <p className="caption">
        数据时点 {formatTime(cases.data?.as_of)}；当前显示 {visible.length} 项，
        共 {rows.length} 项。
      </p>
    </>
  );
}

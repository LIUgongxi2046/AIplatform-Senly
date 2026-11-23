import { lazy, Suspense, useState } from "react";
import { listRuns } from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, ListScreen, StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { formatMoment, openScreen, statusClass, useLoad } from "./common";
import { screenDefinition } from "./screens-data";

const WorkflowEditorPage = lazy(() => import("../catalog/WorkflowEditorPage"));

function AuthorizedRunDirectory({ api }: ScreenProps) {
  const screen = screenDefinition("F10");
  const [query, setQuery] = useState("");
  const runs = useLoad(
    (signal) => listRuns(api, signal, { search: query || null, limit: 50 }),
    [api, query],
  );

  if (runs.status === "loading") return <StatusPanel state="loading" />;
  if (runs.status === "error") return <ErrorPanel error={runs.error} />;

  return (
    <ListScreen
      screen={screen}
      actions={
        <>
          <ActionLink href="#F02" label="返回编排" kind="button" />
          <ActionLink href="#F05" label="节点运行记录" kind="button" />
        </>
      }
      toolbar={{
        statuses: ["运行中", "已完成", "等待人工", "失败"],
        activeStatus: "全部",
        onStatusChange: () => undefined,
        query,
        onQueryChange: setQuery,
        onExport: () => undefined,
        searchLabel: "搜索运行",
      }}
      table={{
        columns: [
          { header: "Run" },
          { header: "开始时间" },
          { header: "执行状态" },
          { header: "节点" },
          { header: "操作" },
        ],
        rows: runs.data.items.map((run) => ({
          cells: [
            run.run_id,
            formatMoment(run.created_at),
            statusClass(run.execution_state),
            "—",
            "查看运行",
          ],
          record: { run_id: run.run_id },
          target: "R09",
        })),
        target: "R09",
        onOpen: (row) => {
          const record = row.record as { run_id?: string } | undefined;
          if (record?.run_id) openScreen("R09", { run: record.run_id });
        },
      }}
      pagination={{
        total: runs.data.items.length,
        page: 1,
        pageSize: 8,
        onPageChange: () => undefined,
        onPageSizeChange: () => undefined,
      }}
      empty={{
        title: "暂无运行记录",
        description: "当前范围没有流程运行记录。",
        onClear: () => setQuery(""),
      }}
    />
  );
}

export default function FlowRunRecordsPage(screen: ScreenProps) {
  return screen.params.has("project") ? (
    <Suspense fallback={<StatusPanel state="loading" />}>
      <WorkflowEditorPage {...screen} />
    </Suspense>
  ) : (
    <AuthorizedRunDirectory {...screen} />
  );
}

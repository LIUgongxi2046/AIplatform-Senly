import { listWaits } from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ActionLink,
  ListScreen,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { formatMoment, openScreen, useLoad } from "./common";
import { screenDefinition } from "./screens-data";

export default function HumanInputTasksPage({ api }: ScreenProps) {
  const screen = screenDefinition("F13");
  const waits = useLoad(
    (signal) => listWaits(api, signal, { kind: "HUMAN", status: "Pending", limit: 100 }),
    [api],
  );

  if (waits.status === "loading") return <StatusPanel state="loading" />;
  if (waits.status === "error") return <ErrorPanel error={waits.error} />;

  return (
    <ListScreen
      screen={screen}
      actions={
        <>
          <ActionLink href="#F02" label="返回编排" kind="button" />
          <ActionLink href="#F10" label="查看运行历史" kind="button" />
        </>
      }
      toolbar={{
        statuses: ["待处理", "已处理"],
        activeStatus: "全部",
        onStatusChange: () => undefined,
        query: "",
        onQueryChange: () => undefined,
        onExport: () => undefined,
        searchLabel: "搜索人工任务",
      }}
      table={{
        columns: [
          { header: "任务队列" },
          { header: "关联任务" },
          { header: "处理期限" },
          { header: "责任岗位" },
          { header: "状态" },
        ],
        rows: waits.data.items.map((item) => ({
          cells: [
            item.question ?? "人工输入任务",
            item.run_id,
            formatMoment(item.expires_at),
            item.responsible_role ?? "当前责任岗位",
            "待处理",
          ],
          record: { run_id: item.run_id, wait_id: item.wait_id },
          target: "R03",
        })),
        target: "R03",
        onOpen: (row) => {
          const record = row.record as { run_id?: string; wait_id?: string } | undefined;
          if (record?.run_id)
            openScreen("R03", { run: record.run_id, wait: record.wait_id });
        },
      }}
      pagination={{
        total: waits.data.items.length,
        page: 1,
        pageSize: 8,
        onPageChange: () => undefined,
        onPageSizeChange: () => undefined,
      }}
      empty={{
        title: "当前范围没有人工任务",
        description: "运行产生人工等待后，这里显示责任岗位的待处理任务。",
        onClear: () => undefined,
      }}
    />
  );
}

import { getSummary, listNotifications, listRuns } from "./api";
import { useState } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ActionLink,
  Metrics,
  PageHead,
  Panel,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { formatMoment, openScreen, statusClass, useLoad } from "./common";
import { screenDefinition } from "./screens-data";
import { useNotificationAction } from "./useNotificationAction";
import { useNotificationRevision } from "../../app/useNotificationDelivery";

export default function WorkbenchPage({ api, context }: ScreenProps) {
  const screen = screenDefinition("H01");
  const summary = useLoad((signal) => getSummary(api, signal), [api]);
  const [notificationAttempt, setNotificationAttempt] = useState(0);
  const notificationRevision = useNotificationRevision(context);
  const notifications = useLoad(
    (signal) => listNotifications(api, context, signal, { limit: 5 }),
    [api, context.request_epoch, notificationAttempt, notificationRevision],
  );
  const runs = useLoad((signal) => listRuns(api, signal, { limit: 5 }), [api]);
  const notificationAction = useNotificationAction(api, context);

  return (
    <>
      <PageHead
        title={screen.title}
        actions={<ActionLink href="#R01" label="查看全部任务" kind="button" />}
      />
      <p className="dev7-intro">
        当前范围的任务、人工待办与运行状态由服务端记录汇总。
      </p>
      {summary.status === "loading" && <StatusPanel state="loading" />}
      {summary.status === "error" && <ErrorPanel error={summary.error} />}
      {summary.status === "ready" && (
        <Metrics
          items={[
            {
              label: "当前范围任务",
              value: String(summary.data.total),
              icon: "zap",
            },
            {
              label: "待我处理",
              value: String(summary.data.pending_waits),
              icon: "list-todo",
            },
            {
              label: "运行中",
              value: String(summary.data.states.Running ?? 0),
              icon: "activity",
            },
            {
              label: "已完成",
              value: String(summary.data.states.Succeeded ?? 0),
              icon: "check",
            },
          ]}
        />
      )}
      <div className="grid-two">
        <Panel title="我的待办">
          {notificationAction.error !== null && (
            <ErrorPanel error={notificationAction.error} />
          )}
          {(notificationAction.error !== null ||
            notifications.status === "error") && (
            <button
              type="button"
              className="button"
              onClick={() => {
                notificationAction.prepareReread();
                setNotificationAttempt((value) => value + 1);
              }}
            >
              重新读取通知
            </button>
          )}
          {notifications.status === "loading" && (
            <StatusPanel state="loading" />
          )}
          {notifications.status === "error" && (
            <ErrorPanel error={notifications.error} />
          )}
          {notifications.status === "ready" &&
            (notifications.data.items.length === 0 ? (
              <p className="empty-copy">当前没有待处理通知。</p>
            ) : (
              <ul className="insight-list">
                {notifications.data.items.map((item) => (
                  <li key={item.resource_id} className="insight-row">
                    <div>
                      <strong>{item.title}</strong>
                      <p>
                        {formatMoment(item.source_occurred_at)} ·{" "}
                        {item.read_state === "READ" ? "已读" : "未读"}
                      </p>
                    </div>
                    <button
                      type="button"
                      className="text-button"
                      disabled={notificationAction.pending}
                      onClick={() => notificationAction.open(item)}
                    >
                      打开关联任务
                    </button>
                  </li>
                ))}
              </ul>
            ))}
        </Panel>
        <Panel title="最近任务">
          {runs.status === "loading" && <StatusPanel state="loading" />}
          {runs.status === "error" && <ErrorPanel error={runs.error} />}
          {runs.status === "ready" &&
            (runs.data.items.length === 0 ? (
              <p className="empty-copy">当前范围没有运行记录。</p>
            ) : (
              <ul className="insight-list">
                {runs.data.items.map((run) => (
                  <li key={run.run_id} className="insight-row">
                    <div>
                      <strong>{run.run_id}</strong>
                      <p>
                        {statusClass(run.execution_state)} ·{" "}
                        {formatMoment(run.created_at)}
                      </p>
                    </div>
                    <button
                      type="button"
                      className="text-button"
                      onClick={() => openScreen("R02", { run: run.run_id })}
                    >
                      查看任务
                    </button>
                  </li>
                ))}
              </ul>
            ))}
        </Panel>
      </div>
      {summary.status === "ready" && (
        <div className="section-space">
          <Panel title="工作概览">
            <p>
              当前范围共 {summary.data.total} 项任务，待处理{" "}
              {summary.data.pending_waits} 项。
              任务执行状态、业务状态、计量状态与审计状态分别记录。
            </p>
          </Panel>
        </div>
      )}
    </>
  );
}

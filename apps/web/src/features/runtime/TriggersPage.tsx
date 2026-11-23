import { useState } from "react";
import {
  listTriggerStateHistory,
  listTriggers,
  setTriggerState,
  type TriggerView,
} from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ActionLink,
  ListScreen,
  Panel,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { formatMoment, useLoad } from "./common";
import { screenDefinition } from "./screens-data";

const scheduleResult = {
  CREATED: "已创建任务",
  MISSED: "已错过启动窗口",
  REJECTED: "触发被拒绝",
  SKIPPED_OVERLAP: "达到并发上限",
  CANCELLED: "触发器已停用",
};

function nextExecution(item: TriggerView) {
  if (!item.schedule) return "未登记";
  if (!item.enabled) return "已停用";
  if (!item.schedule.next_run_at) return "暂无后续执行";
  return new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: item.schedule.timezone,
  }).format(new Date(item.schedule.next_run_at));
}

function TriggerHistory({
  api,
  trigger,
}: {
  api: ScreenProps["api"];
  trigger: TriggerView;
}) {
  const { application_id, node_key } = trigger;
  const [cursor, setCursor] = useState<string | null>(null);
  const history = useLoad(
    (signal) => listTriggerStateHistory(api, trigger, cursor, signal),
    [api, application_id, node_key, cursor],
  );
  if (history.status === "loading") return <StatusPanel state="loading" />;
  if (history.status === "error") return <ErrorPanel error={history.error} />;
  const { data } = history;
  if (data.application_id !== application_id || data.node_key !== node_key)
    throw new Error("启停历史与当前触发器不一致");

  return (
    <>
      {data.items.length === 0 ? (
        <p>当前触发器暂无启停记录。</p>
      ) : (
        <div className="table-wrap">
          <table aria-label="触发器启停历史">
            <thead>
              <tr>
                <th scope="col">登记时间</th>
                <th scope="col">状态</th>
                <th scope="col">来源任务</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item, index) => (
                <tr key={index}>
                  <td>
                    <time dateTime={item.occurred_at}>
                      {formatMoment(item.occurred_at)}
                    </time>
                  </td>
                  <td>
                    <span className="pill">
                      {item.enabled ? "启用" : "停用"}
                    </span>
                  </td>
                  <td>
                    <ActionLink
                      href={`#R02?run=${encodeURIComponent(item.source_run_id)}`}
                      label={item.source_run_id}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {(cursor !== null || data.next_cursor !== null) && (
        <div className="form-actions" aria-label="启停历史分页">
          <button
            type="button"
            className="button"
            disabled={cursor === null}
            onClick={() => setCursor(null)}
          >
            返回第一页
          </button>
          <button
            type="button"
            className="button"
            disabled={data.next_cursor === null}
            onClick={() => setCursor(data.next_cursor)}
          >
            下一页
          </button>
        </div>
      )}
    </>
  );
}

export default function TriggersPage({ api }: ScreenProps) {
  return <PublishedTriggers api={api} />;
}

export function PublishedTriggers({
  api,
  applicationId,
}: {
  api: ScreenProps["api"];
  applicationId?: string;
}) {
  const screen = screenDefinition("F08");
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [selection, setSelection] = useState<string | null>(null);
  const triggers = useLoad(
    (signal) => listTriggers(api, signal),
    [api, revision],
  );

  if (triggers.status === "loading") return <StatusPanel state="loading" />;
  if (triggers.status === "error") return <ErrorPanel error={triggers.error} />;
  const items = applicationId
    ? triggers.data.items.filter(
        (item) => item.application_id === applicationId,
      )
    : triggers.data.items;
  const selected = items.find(
    (item) => `${item.application_id}/${item.node_key}` === selection,
  );

  const toggle = async (
    application_id: string,
    node_key: string,
    enabled: boolean,
  ) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await setTriggerState(
        api,
        node_key,
        application_id,
        enabled,
        crypto.randomUUID(),
        new AbortController().signal,
      );
      setSelection(`${application_id}/${node_key}`);
      setRevision((value) => value + 1);
    } catch (failure: unknown) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {busy && <StatusPanel state="loading">正在保存触发器状态</StatusPanel>}
      {error !== null && <ErrorPanel error={error} />}
      {!applicationId && (
        <ListScreen
          screen={screen}
          actions={
            <>
              <ActionLink href="#F02" label="返回编排" kind="button" />
              <ActionLink
                href="#F10"
                label="查看运行与人工记录"
                kind="button"
              />
            </>
          }
          toolbar={{
            statuses: ["启用", "停用"],
            activeStatus: "全部",
            onStatusChange: () => undefined,
            query: "",
            onQueryChange: () => undefined,
            onExport: () => undefined,
            searchLabel: "搜索触发器",
          }}
          table={{
            columns: [
              { header: "触发器" },
              { header: "类型" },
              { header: "下次执行" },
              { header: "最近结果" },
              { header: "状态" },
            ],
            rows: items.map((item) => ({
              cells: [
                item.node_key,
                {
                  "trigger-schedule": "定时触发",
                  "trigger-webhook": "Webhook 触发",
                  "trigger-plugin": "插件事件",
                }[item.node_key.replace(/:.*/, "")] ?? "触发类型未登记",
                nextExecution(item),
                item.schedule?.last_disposition
                  ? scheduleResult[item.schedule.last_disposition]
                  : "未登记",
                item.enabled ? "启用" : "停用",
              ],
              record: item,
            })),
            target: "F08",
          }}
          pagination={{
            total: items.length,
            page: 1,
            pageSize: 8,
            onPageChange: () => undefined,
            onPageSizeChange: () => undefined,
          }}
          empty={{
            title: "当前范围没有触发器",
            description:
              "发布记录中出现 trigger- 节点后，这里显示真实触发器配置。",
            onClear: () => undefined,
          }}
        />
      )}
      {(items.length > 0 || applicationId) && (
        <div className="section-space">
          <Panel title={applicationId ? "已发布触发器" : "当前流程配置"}>
            {items.length === 0 && <p>当前应用暂无可读取的触发器运行记录。</p>}
            <ul className="insight-list">
              {items.map((item) => (
                <li
                  key={item.application_id + item.node_key}
                  className="insight-row"
                >
                  <div>
                    <strong>{item.node_key}</strong>
                    <p>
                      应用 {item.application_id} · 队列 {item.queue} · 依赖{" "}
                      {item.dependencies.length === 0
                        ? "无"
                        : item.dependencies.join("、")}
                    </p>
                    {item.schedule && (
                      <p>
                        Cron {item.schedule.cron} · 时区{" "}
                        {item.schedule.timezone} · 发布版本{" "}
                        {item.schedule.trigger_revision}
                      </p>
                    )}
                    {applicationId && (
                      <p>
                        {item.enabled ? "启用" : "停用"} · {nextExecution(item)}
                        {item.schedule?.last_disposition &&
                          " · " +
                            scheduleResult[item.schedule.last_disposition]}
                      </p>
                    )}
                  </div>
                  <button
                    type="button"
                    className="button"
                    onClick={() =>
                      setSelection(`${item.application_id}/${item.node_key}`)
                    }
                  >
                    启停历史
                  </button>
                  <button
                    type="button"
                    className="button"
                    disabled={busy}
                    onClick={() =>
                      void toggle(
                        item.application_id,
                        item.node_key,
                        !item.enabled,
                      )
                    }
                  >
                    {item.enabled ? "停用" : "启用"}
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      )}
      {selected && (
        <div className="section-space">
          <Panel title={applicationId ? "发布启停历史" : "已登记配置"}>
            <TriggerHistory
              key={`${selection}:${revision}`}
              api={api}
              trigger={selected}
            />
          </Panel>
        </div>
      )}
    </>
  );
}

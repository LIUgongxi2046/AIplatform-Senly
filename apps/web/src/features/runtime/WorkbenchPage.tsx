import { useState } from "react";
import { organizationName } from "../../app/context";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ActionLink,
  Icon,
  Panel,
  Pill,
  ScreenLink,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import {
  readCases,
  readHandoffs,
  readWorkItems,
} from "../cases/api";
import { statusGroup, statusText } from "../cases/shared";
import { formatMoment, openScreen, statusClass, useLoad } from "./common";
import { getSummary, listNotifications } from "./api";
import { useNotificationAction } from "./useNotificationAction";
import { useNotificationRevision } from "../../app/useNotificationDelivery";

const QUICK_ENTRIES = {
  employee: [
    {
      id: "A01",
      title: "使用智能体",
      subtitle: "按业务目标选择能力",
      icon: "box",
    },
    {
      id: "W06",
      title: "工作计划",
      subtitle: "按时间或业务事件执行",
      icon: "clock",
    },
    {
      id: "W12",
      title: "成果文件",
      subtitle: "复核、接收与交付",
      icon: "file-text",
    },
    {
      id: "B02",
      title: "提交需求",
      subtitle: "描述业务问题与验收标准",
      icon: "plus",
    },
  ],
  developer: [
    {
      id: "D01",
      title: "开发项目",
      subtitle: "维护应用草稿与版本发布",
      icon: "box",
    },
    {
      id: "F01",
      title: "工作流资产",
      subtitle: "编排节点与人工介入步骤",
      icon: "workflow",
    },
    {
      id: "K01",
      title: "知识空间",
      subtitle: "检索测试与资料版本核查",
      icon: "book-open",
    },
    {
      id: "J01",
      title: "测试与评估",
      subtitle: "评估实验与发布准入核查",
      icon: "chart-no-axes-combined",
    },
  ],
  governance: [
    {
      id: "B15",
      title: "业务价值",
      subtitle: "采用、完成与业务依据",
      icon: "chart-no-axes-combined",
    },
    {
      id: "V03",
      title: "告警中心",
      subtitle: "节点异常与处置进度",
      icon: "bell",
    },
    {
      id: "Y22",
      title: "HeySenly 记录",
      subtitle: "员工问题、窗口与指导记录",
      icon: "monitor",
    },
    {
      id: "K20",
      title: "企业知识审核",
      subtitle: "审核上报与发布版本",
      icon: "book-open",
    },
  ],
} as const;

export default function WorkbenchPage({
  api,
  context,
  workbench,
}: ScreenProps) {
  const summary = useLoad((signal) => getSummary(api, signal), [api, context.request_epoch]);
  const [notificationAttempt, setNotificationAttempt] = useState(0);
  const notificationRevision = useNotificationRevision(context);
  const notifications = useLoad(
    (signal) => listNotifications(api, context, signal, { limit: 5 }),
    [api, context.request_epoch, notificationAttempt, notificationRevision],
  );
  const businessTodos = useLoad(
    async (signal) => {
      try {
        const [cases, workItems, handoffs] = await Promise.all([
          readCases(api, signal, { limit: 20 }),
          readWorkItems(api, signal, { limit: 50 }),
          readHandoffs(api, signal, { limit: 20 }),
        ]);
        return { cases, workItems, handoffs };
      } catch (error) {
        if (
          error instanceof ApiError &&
          (error.status === 403 || error.status === 404)
        ) {
          return null;
        }
        throw error;
      }
    },
    [api, context.request_epoch, context.principal_id],
  );
  const notificationAction = useNotificationAction(api, context);
  const heroTitle =
    workbench === "developer"
      ? "开发工作台"
      : workbench === "governance"
        ? "管理工作台"
        : "业务工作台";
  const quickItems = QUICK_ENTRIES[workbench] ?? QUICK_ENTRIES.employee;

  return (
    <div data-workspace-v7="">
      <div
        className="home-hero experience-hero"
        data-workspace-hero-v9={workbench}
      >
        <div className="hero-content">
          <span className="date-label">当前范围 · {organizationName(context)}</span>
          <h1 id={`workspace-title-v9-${workbench}`} data-workspace-title-v9="">
            {heroTitle}
          </h1>
          <div className="hero-caption">
            <Pill value="服务端实时汇总" />
            <span>当前范围的任务、人工待办与运行状态由服务端记录汇总。</span>
          </div>
        </div>
        <img
          className="hero-character"
          src="/prototype/assets/master/ip-welcome.png"
          alt="Senly 助手"
        />
        <div className="hero-orbit" aria-hidden="true" />
      </div>
      {summary.status === "loading" && <StatusPanel state="loading" />}
      {summary.status === "error" && <ErrorPanel error={summary.error} onRead={summary.reload} />}
      {summary.status === "ready" && (
        <div className="metric-grid">
          <ScreenLink
            className="metric work7-metric"
            href="#H02"
            aria-label="查看当前范围任务明细"
          >
            <div className="metric-label">
              <Icon name="zap" />
              当前范围任务
              <span className="work7-metric-arrow" aria-hidden="true">
                ↗
              </span>
            </div>
            <div className="metric-number">{String(summary.data.total)}</div>
            <small>查看统计明细与分布</small>
          </ScreenLink>
          <ScreenLink
            className="metric work7-metric"
            href="#H02"
            aria-label="查看待我处理明细"
          >
            <div className="metric-label">
              <Icon name="list-todo" />
              待我处理
              <span className="work7-metric-arrow" aria-hidden="true">
                ↗
              </span>
            </div>
            <div className="metric-number">
              {String(summary.data.pending_waits)}
            </div>
            <small>运行待办与业务确认</small>
          </ScreenLink>
          <ScreenLink
            className="metric work7-metric"
            href="#H02"
            aria-label="查看运行中任务明细"
          >
            <div className="metric-label">
              <Icon name="activity" />
              运行中
              <span className="work7-metric-arrow" aria-hidden="true">
                ↗
              </span>
            </div>
            <div className="metric-number">
              {String(summary.data.states.Running ?? 0)}
            </div>
            <small>持续执行中任务</small>
          </ScreenLink>
          <ScreenLink
            className="metric work7-metric"
            href="#H02"
            aria-label="查看已完成任务明细"
          >
            <div className="metric-label">
              <Icon name="check" />
              已完成
              <span className="work7-metric-arrow" aria-hidden="true">
                ↗
              </span>
            </div>
            <div className="metric-number">
              {String(summary.data.states.Succeeded ?? 0)}
            </div>
            <small>四项状态已完整留痕</small>
          </ScreenLink>
        </div>
      )}
      <div className="quick-grid experience-quick section-space">
        {quickItems.map((item) => (
          <ScreenLink key={item.id} className="quick" href={`#${item.id}`}>
            <span className="icon-tile">
              <Icon name={item.icon} />
            </span>
            <span>
              {item.title}
              <small>{item.subtitle}</small>
            </span>
          </ScreenLink>
        ))}
      </div>
      <div className="grid-two section-space">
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
                    <div className="insight-row-body">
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
        <Panel
          title="最近任务"
          action={<ActionLink href="#R01" label="查看全部任务" kind="text-button" />}
        >
          {summary.status === "loading" && <StatusPanel state="loading" />}
          {summary.status === "error" && <ErrorPanel error={summary.error} onRead={summary.reload} />}
          {summary.status === "ready" &&
            (summary.data.recent_runs.length === 0 ? (
              <p className="empty-copy">当前范围没有运行记录。</p>
            ) : (
              <ul className="insight-list">
                {summary.data.recent_runs.map((run) => (
                  <li key={run.run_id} className="insight-row">
                    <div className="insight-row-body">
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
            <p className="caption">
              当前范围共 {summary.data.total} 项任务，待处理{" "}
              {summary.data.pending_waits} 项。
              任务执行状态、业务状态、计量状态与审计状态分别记录。
            </p>
          </Panel>
        </div>
      )}
      {businessTodos.status === "ready" && businessTodos.data !== null && (
        <div className="section-space">
          <Panel
            title="业务事项与跨岗交接"
            action={
              <div className="actions">
                <ActionLink href="#W01" label="进入我的任务（W01）" kind="button" />
                <ActionLink href="#I01" label="供应链库存工作台（I01）" kind="button" />
                <ActionLink href="#R03" label="人工审批队列（R03）" kind="button" />
                <ActionLink href="#P01" label="药事复核工作台（P01）" kind="button" />
                <ActionLink href="#C13" label="交接接收确认（C13）" kind="button" />
              </div>
            }
          >
            {(() => {
              const allCases = businessTodos.data.cases.items;
              const allHandoffs = businessTodos.data.handoffs.items;
              const openCases = allCases.filter(
                (item) => statusGroup(item.status) === "待处理",
              );
              const supplyOpenCount = openCases.filter(
                (item) =>
                  item.source_refs.some((ref) =>
                    ref.startsWith("inventory_approval/"),
                  ) || item.title.includes("库存调拨审批"),
              ).length;
              const pharmacyOpenCount = openCases.filter(
                (item) =>
                  item.source_refs.some(
                    (ref) =>
                      ref.startsWith("pharmacy_task/") ||
                      ref.startsWith("pharmacy_material/"),
                  ) || item.title.includes("药事处方复核"),
              ).length;
              const pendingIncomingHandoffs = allHandoffs.filter(
                (hf) =>
                  hf.receiver_id === context.principal_id &&
                  hf.status === "AwaitingReceipt",
              );
              const completedCount = allCases.filter(
                (item) => item.status === "Completed",
              ).length;
              return (
                <>
                  <p className="caption">
                    待办业务事项 {openCases.length} 项（供应链审批 {supplyOpenCount}{" "}
                    项 · 药事复核 {pharmacyOpenCount} 项），待我签收交接{" "}
                    {pendingIncomingHandoffs.length} 项，已结案事项{" "}
                    {completedCount} 项，工作项共{" "}
                    {businessTodos.data.workItems.items.length} 条。
                  </p>
                  {allCases.length === 0 ? (
                    <p className="empty-copy">
                      当前授权范围暂无业务待办事项，可前往 I01 或 P01 发起业务闭环。
                    </p>
                  ) : (
                    <ul className="insight-list">
                      {allCases.slice(0, 5).map((item) => {
                        const isInventory =
                          item.source_refs.some((ref) =>
                            ref.startsWith("inventory_approval/"),
                          ) || item.title.includes("库存调拨审批");
                        const isPharmacy =
                          item.source_refs.some(
                            (ref) =>
                              ref.startsWith("pharmacy_task/") ||
                              ref.startsWith("pharmacy_material/"),
                          ) || item.title.includes("药事处方复核");
                        const lineName = isInventory
                          ? "供应链库存"
                          : isPharmacy
                            ? "药事处方"
                            : "通用业务";
                        const targetScreen = isInventory
                          ? "R03"
                          : isPharmacy
                            ? "P05"
                            : "W01";
                        return (
                          <li key={item.case_id} className="insight-row">
                            <div className="insight-row-body">
                              <div className="insight-row-meta">
                                <strong>{item.title}</strong>
                                <Pill value={lineName} />
                                <Pill value={statusText(item.status)} />
                              </div>
                              <p>
                                责任人 {item.owner_id.slice(0, 8)} · 更新于{" "}
                                {formatMoment(item.updated_at)}
                              </p>
                            </div>
                            <div className="insight-row-actions">
                              <button
                                type="button"
                                className="text-button"
                                onClick={() => openScreen("W01")}
                              >
                                在 W01 处理
                              </button>
                              <button
                                type="button"
                                className="text-button"
                                onClick={() => openScreen(targetScreen)}
                              >
                                前往 {targetScreen}
                              </button>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                  {pendingIncomingHandoffs.length > 0 && (
                    <div className="section-space">
                      <p>
                        <strong>待我签收交接（{pendingIncomingHandoffs.length}）</strong>
                      </p>
                      <ul className="insight-list">
                        {pendingIncomingHandoffs.slice(0, 3).map((hf) => (
                          <li key={hf.handoff_id} className="insight-row">
                            <div className="insight-row-body">
                              <strong>{hf.reason}</strong>
                              <p>
                                接收岗位 {hf.receiver_role} · 更新于{" "}
                                {formatMoment(hf.updated_at)}
                              </p>
                            </div>
                            <div className="insight-row-actions">
                              <button
                                type="button"
                                className="text-button"
                                onClick={() => openScreen("W01")}
                              >
                                去 W01 签收
                              </button>
                              <button
                                type="button"
                                className="text-button"
                                onClick={() =>
                                  openScreen("C13", { handoff: hf.handoff_id })
                                }
                              >
                                交接详情
                              </button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </>
              );
            })()}
          </Panel>
        </div>
      )}
    </div>
  );
}

import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { CaseView, HandoffView, WorkItemView } from "@senly/contracts/cases";
import type { IdentityMappingPage } from "@senly/contracts/identity";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ApiError } from "../../lib/api";
import { validator } from "../../lib/schema";
import { ErrorPanel } from "../../components/States";
import { ProposalTaskLinks } from "../ontology/ActionProposalsPage";
import {
  ActionLink,
  EmptyState,
  Icon,
  Metrics,
  PageHead,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import {
  acceptCase,
  acceptHandoff,
  acceptWorkItem,
  commandKey,
  completeCase,
  completeWorkItem,
  createHandoff,
  decideCase,
  readCases,
  readHandoffs,
  readWorkItems,
  returnHandoff,
} from "./api";
import { formatTime, statusGroup, statusText } from "./shared";

const identityPageValidator = validator<IdentityMappingPage>(
  "urn:senly:lld:identity:1.0.0",
  "IdentityMappingPage",
);

type BusinessLineFilter = "全部" | "供应链库存" | "药事处方";
type StatusFilter = "全部" | "待处理" | "已完成";
type HandoffTab = "待我签收" | "我发起的" | "全部交接";

function businessLineLabel(item: CaseView): string {
  if (
    item.source_refs.some((ref) => ref.startsWith("inventory_approval/")) ||
    item.title.includes("库存调拨审批")
  ) {
    return "供应链库存";
  }
  if (
    item.source_refs.some(
      (ref) =>
        ref.startsWith("pharmacy_task/") || ref.startsWith("pharmacy_material/"),
    ) ||
    item.title.includes("药事处方复核")
  ) {
    return "药事处方";
  }
  return "通用业务事项";
}

function businessTargetScreen(item: CaseView): { id: string; label: string } {
  const line = businessLineLabel(item);
  if (line === "供应链库存") {
    return { id: "R03", label: "前往 R03 库存审批" };
  }
  if (line === "药事处方") {
    return { id: "P05", label: "前往 P05 药师复核" };
  }
  return { id: "C11", label: "查看事项详情" };
}

function handoffStatusText(status: string): string {
  if (status === "AwaitingReceipt") return "待接收签收";
  if (status === "Accepted") return "已签收";
  if (status === "Returned") return "已退回";
  return statusText(status);
}

function priorityLabel(priority: string): string {
  if (priority === "High" || priority === "Urgent") return "高优先级";
  if (priority === "Normal") return "普通";
  if (priority === "Low") return "低";
  return priority;
}

export function MyTasksPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("全部");
  const [lineFilter, setLineFilter] = useState<BusinessLineFilter>("全部");
  const [search, setSearch] = useState("");
  const [handoffTab, setHandoffTab] = useState<HandoffTab>("待我签收");
  const [activeHandoffCaseId, setActiveHandoffCaseId] = useState<string | null>(
    null,
  );
  const [handoffReceiverId, setHandoffReceiverId] = useState("");
  const [handoffReceiverRole, setHandoffReceiverRole] =
    useState("协同办理岗位");
  const [handoffReason, setHandoffReason] = useState(
    "跨岗位协同处理，请协助确认并反馈结果",
  );
  const [handoffSummary, setHandoffSummary] = useState("");
  const [returnReasons, setReturnReasons] = useState<Record<string, string>>(
    {},
  );
  const [feedback, setFeedback] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);

  const casesQuery = useQuery({
    queryKey: resourceKey(context, "w01-cases", { limit: 100 }),
    queryFn: ({ signal }) => readCases(api, signal, { limit: 100 }),
  });
  const workItemsQuery = useQuery({
    queryKey: resourceKey(context, "w01-work-items", { limit: 100 }),
    queryFn: ({ signal }) => readWorkItems(api, signal, { limit: 100 }),
  });
  const handoffsQuery = useQuery({
    queryKey: resourceKey(context, "w01-handoffs", { limit: 100 }),
    queryFn: ({ signal }) => readHandoffs(api, signal, { limit: 100 }),
  });
  const directoryQuery = useQuery({
    queryKey: resourceKey(context, "w01-identity-mappings", { limit: 50 }),
    queryFn: async ({ signal }) => {
      try {
        return await api.read(
          "/api/v1/identity-mappings?limit=50",
          identityPageValidator,
          signal,
        );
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
  });

  const refreshAll = async () => {
    await Promise.all([
      casesQuery.refetch(),
      workItemsQuery.refetch(),
      handoffsQuery.refetch(),
    ]);
  };

  const principalNames = useMemo(() => {
    const map = new Map<string, string>();
    map.set(context.principal_id, "当前登录人");
    for (const entry of directoryQuery.data?.items ?? []) {
      map.set(entry.principal_id, entry.definition.display_name);
    }
    return map;
  }, [context.principal_id, directoryQuery.data]);

  const receiverCandidates = useMemo(
    () =>
      (directoryQuery.data?.items ?? []).filter(
        (entry) => entry.principal_id !== context.principal_id,
      ),
    [context.principal_id, directoryQuery.data],
  );

  const formatPrincipal = (id: string) => {
    const name = principalNames.get(id);
    if (name) return `${name} (${id.slice(0, 8)})`;
    return id.slice(0, 8);
  };

  const caseList = casesQuery.data?.items ?? [];
  const workItemList = workItemsQuery.data?.items ?? [];
  const handoffList = handoffsQuery.data?.items ?? [];

  const workItemsByCase = useMemo(() => {
    const map = new Map<string, WorkItemView[]>();
    for (const wi of workItemList) {
      const existing = map.get(wi.case_id);
      if (existing) existing.push(wi);
      else map.set(wi.case_id, [wi]);
    }
    return map;
  }, [workItemList]);

  const caseTitles = useMemo(() => {
    const map = new Map<string, string>();
    for (const c of caseList) map.set(c.case_id, c.title);
    return map;
  }, [caseList]);

  const claimMutation = useMutation({
    mutationFn: async (item: CaseView) => {
      const controller = new AbortController();
      const linked = workItemsByCase.get(item.case_id) ?? [];
      if (
        item.status === "AwaitingReceipt" &&
        item.owner_id === context.principal_id
      ) {
        await acceptCase(
          api,
          item.case_id,
          { result_refs: [], reason: "在 W01 我的任务工作台领取待办事项" },
          commandKey(`w01-accept-case-${item.case_id}`),
          item.version,
          controller.signal,
        );
      }
      for (const wi of linked) {
        if (
          wi.status === "AwaitingReceipt" &&
          wi.owner_id === context.principal_id
        ) {
          await acceptWorkItem(
            api,
            wi.work_item_id,
            { result_refs: [], reason: "在 W01 领取工作项任务" },
            commandKey(`w01-accept-wi-${wi.work_item_id}`),
            wi.version,
            controller.signal,
          );
        }
      }
    },
    onSuccess: async (_data, item) => {
      setActionError(null);
      setFeedback(`已领取待办「${item.title}」，状态已切换为处理中。`);
      await refreshAll();
    },
    onError: (err) => {
      setFeedback(null);
      setActionError(err);
    },
  });

  const completeMutation = useMutation({
    mutationFn: async (item: CaseView) => {
      const controller = new AbortController();
      const refRoot = item.source_refs[0] ?? `case/${item.case_id}`;
      const linked = workItemsByCase.get(item.case_id) ?? [];
      for (const wi of linked) {
        if (
          wi.status === "AwaitingReceipt" &&
          wi.owner_id === context.principal_id
        ) {
          const accepted = await acceptWorkItem(
            api,
            wi.work_item_id,
            { result_refs: [], reason: "结案前确认领取工作项" },
            commandKey(`w01-preaccept-wi-${wi.work_item_id}`),
            wi.version,
            controller.signal,
          );
          await completeWorkItem(
            api,
            accepted.work_item_id,
            {
              result_refs: [refRoot],
              reason: "在 W01 我的任务完成工作项处理",
            },
            commandKey(`w01-complete-wi-${accepted.work_item_id}`),
            accepted.version,
            controller.signal,
          );
        } else if (
          wi.status === "InProgress" &&
          wi.owner_id === context.principal_id
        ) {
          await completeWorkItem(
            api,
            wi.work_item_id,
            {
              result_refs: [refRoot],
              reason: "在 W01 我的任务完成工作项处理",
            },
            commandKey(`w01-complete-wi-${wi.work_item_id}`),
            wi.version,
            controller.signal,
          );
        }
      }
      let currentCase = item;
      if (
        currentCase.status === "AwaitingReceipt" &&
        currentCase.owner_id === context.principal_id
      ) {
        currentCase = await acceptCase(
          api,
          currentCase.case_id,
          { result_refs: [], reason: "领取事项准备结案" },
          commandKey(`w01-preaccept-case-${currentCase.case_id}`),
          currentCase.version,
          controller.signal,
        );
      }
      if (
        currentCase.status === "InProgress" &&
        currentCase.owner_id === context.principal_id
      ) {
        currentCase = await decideCase(
          api,
          currentCase.case_id,
          {
            decision: "confirm",
            reason: "在 W01 我的任务确认业务处理结果",
            verified: true,
            result_refs: [refRoot],
          },
          commandKey(`w01-decide-case-${currentCase.case_id}`),
          currentCase.version,
          controller.signal,
        );
      }
      if (
        currentCase.status === "AwaitingAcceptance" &&
        currentCase.owner_id === context.principal_id
      ) {
        await completeCase(
          api,
          currentCase.case_id,
          {
            result_refs: [refRoot],
            reason: "在 W01 我的任务完成事项验收并归档终态",
          },
          commandKey(`w01-complete-case-${currentCase.case_id}`),
          currentCase.version,
          controller.signal,
        );
      }
    },
    onSuccess: async (_data, item) => {
      setActionError(null);
      setFeedback(`已完成事项「${item.title}」并归档至已完成终态。`);
      await refreshAll();
    },
    onError: (err) => {
      setFeedback(null);
      setActionError(err);
    },
  });

  const createHandoffMutation = useMutation({
    mutationFn: async (item: CaseView) => {
      const targetId = handoffReceiverId.trim();
      if (!targetId) {
        throw new Error("请选择或输入交接接收人标识");
      }
      const controller = new AbortController();
      const firstRef = item.source_refs[0] ?? `case/${item.case_id}`;
      const baseReason = handoffReason.trim() || "跨岗位协同交接处理";
      const composedReason = handoffSummary.trim()
        ? `${handoffSummary.trim()}；${baseReason}`
        : baseReason;
      return createHandoff(
        api,
        {
          case_id: item.case_id,
          receiver_id: targetId,
          receiver_role: handoffReceiverRole.trim() || "协同办理岗位",
          scope_ref: context.scope_id ?? context.organization_id,
          deadline_at: new Date(Date.now() + 24 * 3600 * 1000).toISOString(),
          reason: composedReason,
          result_refs: [firstRef, ...item.source_refs.slice(1)],
        },
        commandKey(`w01-handoff-create-${item.case_id}`),
        controller.signal,
      );
    },
    onSuccess: async (handoff) => {
      setActionError(null);
      setActiveHandoffCaseId(null);
      setHandoffSummary("");
      setFeedback(
        `已向 ${formatPrincipal(handoff.receiver_id)} 发起跨岗交接（交接编号 ${handoff.handoff_id.slice(0, 8)}）。`,
      );
      await refreshAll();
    },
    onError: (err) => {
      setFeedback(null);
      setActionError(err);
    },
  });

  const acceptHandoffMutation = useMutation({
    mutationFn: async (handoff: HandoffView) => {
      const controller = new AbortController();
      return acceptHandoff(
        api,
        handoff.handoff_id,
        {
          result_refs: handoff.result_refs,
          reason: "在 W01 我的任务确认签收跨岗交接",
        },
        commandKey(`w01-handoff-accept-${handoff.handoff_id}`),
        handoff.version,
        controller.signal,
      );
    },
    onSuccess: async (handoff) => {
      setActionError(null);
      setFeedback(
        `已签收交接 ${handoff.handoff_id.slice(0, 8)}，状态已持久化更新。`,
      );
      await refreshAll();
    },
    onError: (err) => {
      setFeedback(null);
      setActionError(err);
    },
  });

  const returnHandoffMutation = useMutation({
    mutationFn: async (handoff: HandoffView) => {
      const controller = new AbortController();
      const reasonText =
        (returnReasons[handoff.handoff_id] ?? "").trim() ||
        "交接材料或责任边界需补充确认，退回原发起人";
      return returnHandoff(
        api,
        handoff.handoff_id,
        {
          result_refs: handoff.result_refs,
          reason: reasonText,
        },
        commandKey(`w01-handoff-return-${handoff.handoff_id}`),
        handoff.version,
        controller.signal,
      );
    },
    onSuccess: async (handoff) => {
      setActionError(null);
      setFeedback(`已退回交接 ${handoff.handoff_id.slice(0, 8)}。`);
      await refreshAll();
    },
    onError: (err) => {
      setFeedback(null);
      setActionError(err);
    },
  });

  const openCasesCount = caseList.filter(
    (c) => statusGroup(c.status) === "待处理",
  ).length;
  const activeWorkItemsCount = workItemList.filter(
    (w) => w.status === "AwaitingReceipt" || w.status === "InProgress",
  ).length;
  const incomingPendingHandoffs = handoffList.filter(
    (h) =>
      h.receiver_id === context.principal_id && h.status === "AwaitingReceipt",
  );
  const completedCasesCount = caseList.filter(
    (c) => c.status === "Completed",
  ).length;

  const filteredCases = useMemo(() => {
    const keyword = search.trim().toLowerCase();
    return caseList.filter((item) => {
      if (statusFilter !== "全部" && statusGroup(item.status) !== statusFilter) {
        return false;
      }
      if (lineFilter !== "全部" && businessLineLabel(item) !== lineFilter) {
        return false;
      }
      if (!keyword) return true;
      return (
        item.title.toLowerCase().includes(keyword) ||
        item.source_refs.some((ref) => ref.toLowerCase().includes(keyword)) ||
        (item.external_case_id ?? "").toLowerCase().includes(keyword) ||
        item.case_id.toLowerCase().includes(keyword)
      );
    });
  }, [caseList, lineFilter, search, statusFilter]);

  const filteredHandoffs = useMemo(() => {
    if (handoffTab === "待我签收") {
      return handoffList.filter(
        (h) => h.receiver_id === context.principal_id,
      );
    }
    if (handoffTab === "我发起的") {
      return handoffList.filter((h) => h.sender_id === context.principal_id);
    }
    return handoffList;
  }, [context.principal_id, handoffList, handoffTab]);

  const mutating =
    claimMutation.isPending ||
    completeMutation.isPending ||
    createHandoffMutation.isPending ||
    acceptHandoffMutation.isPending ||
    returnHandoffMutation.isPending;

  return (
    <div data-workspace-v7="">
      <PageHead
        title="我的任务与统一待办交接"
        actions={
          <>
            <button
              type="button"
              className="button"
              onClick={() => void refreshAll()}
            >
              刷新任务列表
            </button>
            <ActionLink href="#H01" label="返回业务工作台" kind="button" />
            <ActionLink href="#R03" label="R03 库存审批" kind="button" />
            <ActionLink href="#P05" label="P05 药师复核" kind="button" />
          </>
        }
      />
      <p className="caption">
        统一汇总供应链库存审批与药事处方复核生成的业务待办、工作项及跨岗交接单；所有领取、交接、签收与结案均实时持久化至服务端。
      </p>

      <ProposalTaskLinks api={api} context={context} />

      <Metrics
        items={[
          {
            label: "待处理业务事项",
            value: String(openCasesCount),
            icon: "list-todo",
          },
          {
            label: "待领/进行中工作项",
            value: String(activeWorkItemsCount),
            icon: "activity",
          },
          {
            label: "待我签收交接",
            value: String(incomingPendingHandoffs.length),
            icon: "zap",
          },
          {
            label: "已结案终态事项",
            value: String(completedCasesCount),
            icon: "check",
          },
        ]}
      />

      {feedback && (
        <div className="section-space">
          <div className="saved-status" role="status">
            <Icon name="shield-check" />
            <span>{feedback}</span>
          </div>
        </div>
      )}
      {actionError !== null && (
        <div className="section-space">
          <ErrorPanel error={actionError} />
        </div>
      )}
      {(casesQuery.error !== null ||
        workItemsQuery.error !== null ||
        handoffsQuery.error !== null) && (
        <div className="section-space">
          <ErrorPanel
            error={
              casesQuery.error ?? workItemsQuery.error ?? handoffsQuery.error
            }
          />
        </div>
      )}

      <div className="work7-filter-links">
        {(["全部", "待处理", "已完成"] as StatusFilter[]).map((tab) => (
          <button
            key={tab}
            type="button"
            className={statusFilter === tab ? "button selected" : "button"}
            onClick={() => setStatusFilter(tab)}
          >
            {tab}
          </button>
        ))}
        {(["全部", "供应链库存", "药事处方"] as BusinessLineFilter[]).map(
          (line) => (
            <button
              key={line}
              type="button"
              className={lineFilter === line ? "button selected" : "button"}
              onClick={() => setLineFilter(line)}
            >
              {line === "全部" ? "全部业务线" : line}
            </button>
          ),
        )}
      </div>

      <section className="panel section-space">
        <div className="work7-table-tools">
          <label className="search-field">
            <Icon name="search" />
            <input
              type="search"
              value={search}
              aria-label="搜索业务待办"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="按标题、业务单号或编号搜索"
            />
          </label>
          <span>{filteredCases.length} 条事项</span>
        </div>
        <div className="panel-pad">
          {casesQuery.isPending && workItemsQuery.isPending ? (
            <StatusPanel state="loading" />
          ) : filteredCases.length === 0 ? (
            <EmptyState
              title="当前筛选下暂无业务待办"
              description="可切换状态或业务线筛选，或从 I01 / P01 发起新的业务闭环。"
              onClear={() => {
                setStatusFilter("全部");
                setLineFilter("全部");
                setSearch("");
              }}
            />
          ) : (
            <ul className="insight-list">
              {filteredCases.map((item) => {
                const linkedItems = workItemsByCase.get(item.case_id) ?? [];
                const targetScreen = businessTargetScreen(item);
                const isOwner = item.owner_id === context.principal_id;
                const canClaim =
                  isOwner &&
                  (item.status === "AwaitingReceipt" ||
                    linkedItems.some(
                      (wi) =>
                        wi.status === "AwaitingReceipt" &&
                        wi.owner_id === context.principal_id,
                    ));
                const canComplete =
                  isOwner &&
                  (item.status === "InProgress" ||
                    item.status === "AwaitingAcceptance");
                const isTerminal =
                  item.status === "Completed" || item.status === "Cancelled";
                const handoffOpen = activeHandoffCaseId === item.case_id;

                return (
                  <li key={item.case_id} className="insight-row">
                    <div className="insight-row-body">
                      <div className="insight-row-meta">
                        <strong>{item.title}</strong>
                        <Pill value={statusText(item.status)} />
                        <Pill value={businessLineLabel(item)} />
                        <Pill value={priorityLabel(item.priority)} />
                      </div>
                      <p>
                        事项编号 {item.case_id.slice(0, 8)} · 责任人{" "}
                        {formatPrincipal(item.owner_id)} · 截止{" "}
                        {formatTime(item.deadline_at)} · 更新于{" "}
                        {formatTime(item.updated_at)}
                      </p>
                      {linkedItems.length > 0 && (
                        <div className="insight-row-meta">
                          <span className="caption">工作项：</span>
                          {linkedItems.map((wi) => (
                            <span
                              key={wi.work_item_id}
                              className="insight-row-meta"
                            >
                              <span>{wi.title}</span>
                              <Pill value={statusText(wi.status)} />
                            </span>
                          ))}
                        </div>
                      )}
                      {handoffOpen && (
                        <div className="inline-subpanel">
                          <p>
                            <strong>创建跨岗交接单</strong>
                          </p>
                          <div className="form-grid">
                            <label className="field">
                              <span>接收人员</span>
                              {receiverCandidates.length > 0 ? (
                                <select
                                  value={handoffReceiverId}
                                  onChange={(e) =>
                                    setHandoffReceiverId(e.target.value)
                                  }
                                >
                                  <option value="">请选择接收人</option>
                                  {receiverCandidates.map((candidate) => (
                                    <option
                                      key={candidate.principal_id}
                                      value={candidate.principal_id}
                                    >
                                      {candidate.definition.display_name} (
                                      {candidate.principal_id.slice(0, 8)})
                                    </option>
                                  ))}
                                </select>
                              ) : (
                                <input
                                  type="text"
                                  value={handoffReceiverId}
                                  onChange={(e) =>
                                    setHandoffReceiverId(e.target.value)
                                  }
                                  placeholder="输入接收人 UUID"
                                />
                              )}
                            </label>
                            <label className="field">
                              <span>接收岗位</span>
                              <input
                                type="text"
                                value={handoffReceiverRole}
                                onChange={(e) =>
                                  setHandoffReceiverRole(e.target.value)
                                }
                              />
                            </label>
                            <label className="field">
                              <span>交接范围</span>
                              <input
                                type="text"
                                value={handoffSummary}
                                onChange={(e) =>
                                  setHandoffSummary(e.target.value)
                                }
                                placeholder="填写交接协作范围"
                              />
                            </label>
                            <label className="field">
                              <span>交接原因</span>
                              <input
                                type="text"
                                value={handoffReason}
                                onChange={(e) => setHandoffReason(e.target.value)}
                              />
                            </label>
                          </div>
                          <div className="form-actions">
                            <button
                              type="button"
                              className="button primary"
                              disabled={mutating || !handoffReceiverId.trim()}
                              onClick={() => createHandoffMutation.mutate(item)}
                            >
                              确认发起交接
                            </button>
                            <button
                              type="button"
                              className="button"
                              onClick={() => setActiveHandoffCaseId(null)}
                            >
                              取消
                            </button>
                          </div>
                        </div>
                      )}
                    </div>

                    <div className="insight-row-actions">
                      {canClaim && (
                        <button
                          type="button"
                          className="button primary"
                          disabled={mutating}
                          onClick={() => claimMutation.mutate(item)}
                        >
                          领取待办
                        </button>
                      )}
                      {canComplete && (
                        <button
                          type="button"
                          className="button primary"
                          disabled={mutating}
                          onClick={() => completeMutation.mutate(item)}
                        >
                          处理结案
                        </button>
                      )}
                      {!isTerminal && (
                        <button
                          type="button"
                          className="button"
                          disabled={mutating}
                          onClick={() => {
                            if (handoffOpen) {
                              setActiveHandoffCaseId(null);
                            } else {
                              setActiveHandoffCaseId(item.case_id);
                              const firstCandidate = receiverCandidates[0];
                              if (!handoffReceiverId && firstCandidate) {
                                setHandoffReceiverId(
                                  firstCandidate.principal_id,
                                );
                              }
                            }
                          }}
                        >
                          {handoffOpen ? "收起交接" : "发起交接"}
                        </button>
                      )}
                      <button
                        type="button"
                        className="button"
                        onClick={() => navigate(`/${targetScreen.id}`)}
                      >
                        {targetScreen.label}
                      </button>
                      <Link
                        className="button"
                        to={`/C11?case=${encodeURIComponent(item.case_id)}`}
                      >
                        事项详情
                      </Link>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </section>

      <div className="section-space">
        <Panel title="跨岗交接清单">
          <div className="work7-filter-links">
            {(["待我签收", "我发起的", "全部交接"] as HandoffTab[]).map(
              (tab) => (
                <button
                  key={tab}
                  type="button"
                  className={handoffTab === tab ? "button selected" : "button"}
                  onClick={() => setHandoffTab(tab)}
                >
                  {tab}
                </button>
              ),
            )}
          </div>

          {handoffsQuery.isPending ? (
            <StatusPanel state="loading" />
          ) : filteredHandoffs.length === 0 ? (
            <p className="empty-copy">当前视角暂无跨岗交接单。</p>
          ) : (
            <ul className="insight-list section-space">
              {filteredHandoffs.map((hf) => {
                const isReceiver = hf.receiver_id === context.principal_id;
                const canHandle = isReceiver && hf.status === "AwaitingReceipt";
                const linkedTitle =
                  caseTitles.get(hf.case_id) ?? `事项 ${hf.case_id.slice(0, 8)}`;
                return (
                  <li key={hf.handoff_id} className="insight-row">
                    <div className="insight-row-body">
                      <div className="insight-row-meta">
                        <strong>{linkedTitle}</strong>
                        <Pill value={handoffStatusText(hf.status)} />
                        <Pill value={hf.receiver_role} />
                      </div>
                      <p>
                        {hf.reason} · 发起人 {formatPrincipal(hf.sender_id)} →
                        接收人 {formatPrincipal(hf.receiver_id)} · 版本 v
                        {hf.version} · 更新于 {formatTime(hf.updated_at)}
                      </p>
                      {hf.received_at && (
                        <p>签收时间：{formatTime(hf.received_at)}</p>
                      )}
                    </div>

                    <div className="insight-row-actions">
                      {canHandle && (
                        <>
                          <input
                            type="text"
                            value={returnReasons[hf.handoff_id] ?? ""}
                            onChange={(e) =>
                              setReturnReasons((prev) => ({
                                ...prev,
                                [hf.handoff_id]: e.target.value,
                              }))
                            }
                            placeholder="退回说明（退回时必填）"
                          />
                          <button
                            type="button"
                            className="button primary"
                            disabled={mutating}
                            onClick={() => acceptHandoffMutation.mutate(hf)}
                          >
                            签收交接
                          </button>
                          <button
                            type="button"
                            className="button"
                            disabled={mutating}
                            onClick={() => returnHandoffMutation.mutate(hf)}
                          >
                            退回交接
                          </button>
                        </>
                      )}
                      <Link
                        className="button"
                        to={`/C13?handoff=${encodeURIComponent(hf.handoff_id)}`}
                      >
                        交接详情
                      </Link>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}

export default MyTasksPage;

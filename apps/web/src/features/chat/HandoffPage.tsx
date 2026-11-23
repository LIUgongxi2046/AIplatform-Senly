import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Facts, Panel, Pill } from "../../components/screen";
import {
  acceptHandoff,
  createHandoff,
  getHandoff,
  getRetrieval,
  listHandoffRecipients,
  listHandoffs,
  listRetrievals,
  returnHandoff,
  type Handoff,
} from "./api";

const statusLabel: Record<string, string> = {
  AwaitingReceipt: "待接收",
  Accepted: "已接收",
  Returned: "已退回",
  Completed: "已完成",
  Cancelled: "已取消",
};

function localDeadline(): string {
  const date = new Date(Date.now() + 24 * 60 * 60 * 1000);
  const offset = date.getTimezoneOffset() * 60_000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
}

function ReceiptTable({
  items,
  currentPrincipal,
  onAction,
  busy,
}: {
  items: Handoff[];
  currentPrincipal: string;
  onAction: (item: Handoff, action: "accept" | "return") => void;
  busy: boolean;
}) {
  if (items.length === 0)
    return <StatusPanel state="empty">当前没有交接记录</StatusPanel>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>交接事项</th>
            <th>接收岗位</th>
            <th>期限 / 状态</th>
            <th>相关对象</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.handoff_id}>
              <td>
                {item.reason}
                <small className="caption block">{item.handoff_id}</small>
              </td>
              <td>
                {item.receiver_name}
                <small className="caption block">{item.receiver_role}</small>
              </td>
              <td>
                {new Date(item.deadline_at).toLocaleString("zh-CN")}
                <br />
                <Pill value={statusLabel[item.status] ?? item.status} />
              </td>
              <td>
                <Link to={`/K13?retrieval=${encodeURIComponent(item.retrieval_id)}`}>
                  查看检索记录
                </Link>
              </td>
              <td>
                {item.receiver_id === currentPrincipal &&
                item.status === "AwaitingReceipt" ? (
                  <>
                    <button
                      className="button"
                      type="button"
                      disabled={busy}
                      onClick={() => onAction(item, "accept")}
                    >
                      确认接收
                    </button>{" "}
                    <button
                      className="text-button"
                      type="button"
                      disabled={busy}
                      onClick={() => onAction(item, "return")}
                    >
                      退回
                    </button>
                  </>
                ) : (
                  <Link
                    className="text-button"
                    to={`/W05?handoff=${encodeURIComponent(item.handoff_id)}`}
                  >
                    查看交接
                  </Link>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function HandoffPage({ api, context, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const threadId = params.get("thread");
  const retrievalParam = params.get("retrieval") ?? params.get("run");
  const existingHandoff = params.get("handoff");
  const [receiverId, setReceiverId] = useState("");
  const [receiverRole, setReceiverRole] = useState("内容负责人");
  const [deadline, setDeadline] = useState(localDeadline);
  const [reason, setReason] = useState("");
  const [actionError, setActionError] = useState<unknown>(null);
  const retrievalList = useQuery({
    queryKey: resourceKey(context, "chat-handoff-retrievals", {
      thread: threadId,
    }),
    queryFn: ({ signal }) =>
      listRetrievals(api, signal, {
        thread_id: threadId,
        limit: 20,
      }),
    enabled: retrievalParam === null && threadId !== null,
  });
  const retrievalId =
    retrievalParam ??
    retrievalList.data?.items.find((item) => item.citations.length > 0)
      ?.retrieval_id ??
    retrievalList.data?.items[0]?.retrieval_id ??
    null;
  const retrieval = useQuery({
    queryKey: resourceKey(context, "chat-handoff-retrieval", {
      retrieval: retrievalId,
    }),
    queryFn: ({ signal }) => getRetrieval(api, retrievalId!, signal),
    enabled: retrievalId !== null,
  });
  const recipients = useQuery({
    queryKey: resourceKey(context, "chat-handoff-recipients"),
    queryFn: ({ signal }) => listHandoffRecipients(api, signal),
  });
  const sender = useQuery({
    queryKey: resourceKey(context, "chat-handoffs", { view: "sender" }),
    queryFn: ({ signal }) =>
      listHandoffs(api, signal, { view: "sender", limit: 20 }),
  });
  const receiver = useQuery({
    queryKey: resourceKey(context, "chat-handoffs", { view: "recipient" }),
    queryFn: ({ signal }) =>
      listHandoffs(api, signal, { view: "recipient", limit: 20 }),
  });
  const receipt = useQuery({
    queryKey: resourceKey(context, "chat-handoff", { handoff: existingHandoff }),
    queryFn: ({ signal }) => getHandoff(api, existingHandoff!, signal),
    enabled: existingHandoff !== null,
  });
  const items = useMemo(() => {
    const merged = new Map<string, Handoff>();
    for (const item of [
      ...(sender.data?.items ?? []),
      ...(receiver.data?.items ?? []),
    ])
      merged.set(item.handoff_id, item);
    if (receipt.data) merged.set(receipt.data.handoff_id, receipt.data);
    return [...merged.values()];
  }, [sender.data, receiver.data, receipt.data]);
  const create = useMutation({
    mutationFn: () => {
      if (!retrievalId) throw new Error("缺少可转交的检索记录");
      if (!receiverId) throw new Error("请选择接收人");
      if (!reason.trim()) throw new Error("请填写需要接收人处理的事项");
      if (new Date(deadline).getTime() <= Date.now())
        throw new Error("处理期限必须晚于当前时点");
      return createHandoff(
        api,
        {
          retrieval_id: retrievalId,
          receiver_id: receiverId,
          receiver_role: receiverRole,
          deadline_at: new Date(deadline).toISOString(),
          reason: reason.trim(),
        },
        new AbortController().signal,
      );
    },
    onSuccess: (result) => {
      setReason("");
      setActionError(null);
      void queryClient.invalidateQueries({
        queryKey: resourceKey(context, "chat-handoffs"),
      });
      navigate(`/W05?handoff=${encodeURIComponent(result.handoff_id)}`);
    },
  });
  const decision = useMutation({
    mutationFn: ({
      item,
      action,
    }: {
      item: Handoff;
      action: "accept" | "return";
    }) => {
      const body = {
        expected_version: item.version,
        reason:
          action === "accept"
            ? "接收当前交接事项并开始处理"
            : "退回当前交接事项，请发起人补充材料",
      };
      return action === "accept"
        ? acceptHandoff(api, item.handoff_id, body, new AbortController().signal)
        : returnHandoff(api, item.handoff_id, body, new AbortController().signal);
    },
    onSuccess: () => {
      setActionError(null);
      void queryClient.invalidateQueries({
        queryKey: resourceKey(context, "chat-handoffs"),
      });
      void queryClient.invalidateQueries({
        queryKey: resourceKey(context, "chat-handoff"),
      });
    },
    onError: (error: unknown) => setActionError(error),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setActionError(null);
    create.mutate();
  };
  const needsRetrieval = existingHandoff === null;
  const needsList = retrievalParam === null && threadId !== null;
  if (needsRetrieval && !needsList && retrievalId === null)
    return (
      <StatusPanel state="empty">
        <p>当前没有可转交的知识回答</p>
        <Link to="/W03">返回知识回答</Link>
      </StatusPanel>
    );
  if (
    (needsList && retrievalList.isPending) ||
    (retrievalId !== null && retrieval.isPending) ||
    (existingHandoff !== null && receipt.isPending)
  )
    return <StatusPanel state="loading" />;
  if (retrievalList.isError) return <ErrorPanel error={retrievalList.error} />;
  if (retrieval.isError) return <ErrorPanel error={retrieval.error} />;
  if (receipt.isError) return <ErrorPanel error={receipt.error} />;
  const source = receipt.data ?? retrieval.data;
  return (
    <section aria-label="服务转交">
      <div className="page-head">
        <div className="title-group">
          <h1>转交当前任务</h1>
          <p className="page-breadcrumb">
            从知识回答创建可接收、可退回、可完成的岗位交接
          </p>
        </div>
        <div className="actions">
          <Link
            className="button"
            to={
              threadId
                ? `/W03?thread=${encodeURIComponent(threadId)}`
                : "/W03"
            }
          >
            查看来源任务
          </Link>
        </div>
      </div>
      {create.isError && <ErrorPanel error={create.error} />}
      {actionError !== null && <ErrorPanel error={actionError} />}
      <div className="configuration">
        <section className="panel panel-pad">
          <div className="panel-head">
            <h2>工作交接</h2>
          </div>
          <Facts
            fields={[
              {
                name: "来源任务",
                value: source?.retrieval_id ?? retrievalId ?? "未选择",
              },
              {
                name: "工作事项",
                value:
                  retrieval.data?.question ??
                  receipt.data?.reason ??
                  "当前知识回答",
              },
              {
                name: "当前状态",
                value: receipt.data
                  ? (statusLabel[receipt.data.status] ?? receipt.data.status)
                  : "待创建交接",
              },
              {
                name: "已完成内容",
                value: retrieval.data?.answer
                  ? `已生成 ${retrieval.data.citations.length} 条引用`
                  : "尚无引用",
              },
              {
                name: "成果",
                value: retrieval.data?.citations.length
                  ? retrieval.data.citations
                      .map((item) => item.title)
                      .join("、")
                  : "尚无成果",
              },
            ]}
          />
          <form id="biz-handoff" onSubmit={submit}>
            <label className="field section-space">
              接收岗位
              <select
                name="recipient"
                aria-label="接收岗位"
                value={receiverId}
                onChange={(event) => setReceiverId(event.target.value)}
                disabled={create.isPending}
                required
              >
                <option value="">请选择接收人</option>
                {recipients.data?.items.map((item) => (
                  <option key={item.principal_id} value={item.principal_id}>
                    {item.display_name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field section-space">
              接收岗位名称
              <input
                name="receiver_role"
                aria-label="接收岗位名称"
                value={receiverRole}
                maxLength={128}
                required
                disabled={create.isPending}
                onChange={(event) => setReceiverRole(event.target.value)}
              />
            </label>
            <label className="field section-space">
              处理期限
              <input
                name="deadline"
                type="datetime-local"
                aria-label="处理期限"
                value={deadline}
                required
                disabled={create.isPending}
                onChange={(event) => setDeadline(event.target.value)}
              />
            </label>
            <label className="field section-space">
              需要接收人处理的事项
              <textarea
                name="reason"
                aria-label="需要接收人处理的事项"
                rows={4}
                value={reason}
                maxLength={2000}
                required
                disabled={create.isPending}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
            <div className="form-actions">
              <button
                className="button primary"
                type="submit"
                disabled={create.isPending || recipients.isPending}
              >
                创建交接事项
              </button>
            </div>
          </form>
          {create.isSuccess && (
            <StatusPanel state="waiting">
              交接已创建，等待接收人确认
            </StatusPanel>
          )}
        </section>
        <aside>
          <Panel title="交接边界">
            <p>
              交接包含当前检索记录、回答引用、已完成步骤与成果版本。接收人确认后进入处理；权限与敏感材料按原授权核查。
            </p>
          </Panel>
          <div className="section-space">
            <Panel title="当前回执">
              {receipt.data ? (
                <Facts
                  fields={[
                    { name: "交接编号", value: receipt.data.handoff_id },
                    { name: "接收人", value: receipt.data.receiver_name },
                    {
                      name: "状态",
                      value:
                        statusLabel[receipt.data.status] ?? receipt.data.status,
                    },
                    {
                      name: "处理期限",
                      value: new Date(
                        receipt.data.deadline_at,
                      ).toLocaleString("zh-CN"),
                    },
                  ]}
                />
              ) : (
                <p className="caption">选择交接记录后显示接收回执。</p>
              )}
            </Panel>
          </div>
        </aside>
      </div>
      <div className="section-space">
        <Panel title="跨部门交接与当前回执">
          <ReceiptTable
            items={items}
            currentPrincipal={context.principal_id}
            busy={decision.isPending}
            onAction={(item, action) => decision.mutate({ item, action })}
          />
        </Panel>
      </div>
    </section>
  );
}

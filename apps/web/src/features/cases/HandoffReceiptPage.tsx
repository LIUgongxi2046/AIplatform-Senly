import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  DetailScreen,
  Panel,
  StatusPanel,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import {
  acceptHandoff,
  commandKey,
  completeCase,
  readHandoff,
  recordCaseReceipt,
  returnHandoff,
} from "./api";
import {
  allowed,
  commandError,
  formatTime,
  StateView,
  statusText,
  timelines,
  useWorkbench,
} from "./shared";

const screen: ScreenDefinition = {
  screen_id: "C13",
  title: "交接回执",
  module: "客户服务",
  layout: "detail",
  fields: [],
  sections: [
    { id: "C12", label: "跨岗交接", href: "#C12" },
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "A01", label: "智能体中心", href: "#A01" },
    { id: "C01", label: "服务工单", href: "#C01" },
    { id: "C10", label: "运营事项", href: "#C10" },
    { id: "C11", label: "事项调查", href: "#C11" },
    { id: "W05", label: "新建交接", href: "#W05" },
    { id: "C06", label: "会员触达", href: "#C06" },
  ],
  primary_action: "确认接收",
  role: "接收岗位",
};

export function HandoffReceiptPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const handoffId = params.get("handoff") ?? "";
  const fallbackCase = params.get("case") ?? "";
  const handoffQuery = useQuery({
    queryKey: resourceKey(context, "handoff", { handoffId }),
    queryFn: ({ signal }) => readHandoff(api, handoffId, signal),
    enabled: handoffId.length > 0,
  });
  const caseId = fallbackCase || handoffQuery.data?.case_id || "";
  const workbench = useWorkbench(api, context, caseId);
  const handoff =
    handoffQuery.data ??
    workbench.data?.handoffs.find((item) => item.handoff_id === handoffId);
  const [reason, setReason] = useState("");
  const [evidence, setEvidence] = useState("");
  const acceptKey = useMemo(() => commandKey("accept"), [handoffId]);
  const returnKey = useMemo(() => commandKey("return"), [handoffId]);
  const accept = useMutation({
    mutationFn: async () => {
      if (!handoff) throw new Error("当前范围没有对应交接");
      const refs = evidence
        .split(/[,，\n、]/)
        .map((item) => item.trim())
        .filter((item) => item.length > 0);
      const accepted = await acceptHandoff(
        api,
        handoff.handoff_id,
        { reason: reason.trim(), result_refs: refs },
        acceptKey,
        handoff.version,
        new AbortController().signal,
      );
      if (refs.length === 0) return accepted;
      const resultRefs = refs as [string, ...string[]];
      await recordCaseReceipt(
        api,
        handoff.case_id,
        { reason: reason.trim(), result_refs: resultRefs },
        commandKey("receipt"),
        workbench.data?.case.version ?? "0",
        new AbortController().signal,
      );
      await completeCase(
        api,
        handoff.case_id,
        { reason: reason.trim(), result_refs: resultRefs },
        commandKey("complete"),
        String(Number(workbench.data?.case.version ?? "0") + 1),
        new AbortController().signal,
      );
      return accepted;
    },
    onSuccess: () => {
      if (handoff)
        navigate(`/C11?case=${encodeURIComponent(handoff.case_id)}`);
    },
  });
  const returned = useMutation({
    mutationFn: async () => {
      if (!handoff) throw new Error("当前范围没有对应交接");
      return returnHandoff(
        api,
        handoff.handoff_id,
        {
          reason: reason.trim(),
          result_refs: evidence
            .split(/[,，\n、]/)
            .map((item) => item.trim())
            .filter((item) => item.length > 0),
        },
        returnKey,
        handoff.version,
        new AbortController().signal,
      );
    },
  });
  if (!handoffId)
    return (
      <StatusPanel state="error">
        <p>缺少交接标识，请从事项调查进入</p>
        <Link to="/C10">返回运营事项</Link>
      </StatusPanel>
    );
  const canAccept = handoff?.status === "AwaitingReceipt";
  const canReturn = handoff?.status === "AwaitingReceipt";
  const terminal =
    handoff?.status === "Accepted" ||
    handoff?.status === "Returned" ||
    handoff?.status === "Cancelled" ||
    workbench.data?.case.status === "Cancelled";
  const fields: FieldEntry[] = handoff
    ? [
        { name: "交接编号", value: handoff.handoff_id },
        { name: "接收状态", value: statusText(handoff.status) },
        { name: "当前责任人", value: handoff.receiver_id },
        { name: "接收岗位", value: handoff.receiver_role },
        {
          name: "证据",
          value: handoff.result_refs.join("、") || "尚未提交处理证据",
        },
        { name: "超时升级", value: formatTime(handoff.deadline_at) },
        {
          name: "原事项",
          value: workbench.data?.case.title ?? handoff.case_id,
        },
      ]
    : [];
  return (
    <>
      <StateView
        pending={handoffQuery.isLoading || workbench.isLoading}
        error={handoffQuery.error ?? workbench.error}
      >
        {workbench.data && !handoff ? (
          <StatusPanel state="empty">
            当前事项没有对应交接记录
          </StatusPanel>
        ) : null}
        {workbench.data && handoff ? (
          <DetailScreen
            screen={screen}
            parent={{ id: "C12", label: "跨岗交接" }}
            sections={screen.sections}
            fields={fields}
            actions={
              <div className="actions">
                <button
                  type="button"
                  className="button primary"
                  disabled={
                    !canAccept ||
                    !allowed(workbench.data, "handoff.accept") ||
                    accept.isPending ||
                    reason.trim().length === 0 ||
                    evidence.trim().length === 0
                  }
                  onClick={() => accept.mutate()}
                >
                  {accept.isPending ? "正在接收" : "确认接收"}
                </button>
                <button
                  type="button"
                  className="button"
                  disabled={
                    !canReturn ||
                    !allowed(workbench.data, "handoff.return") ||
                    returned.isPending ||
                    reason.trim().length === 0
                  }
                  onClick={() => returned.mutate()}
                >
                  退回补充材料
                </button>
              </div>
            }
            activity={workbench.data.timeline.map((entry) => ({
              avatar: entry.actor_id.slice(0, 1),
              name: entry.title,
              description: `${entry.detail} · ${formatTime(entry.at)}`,
            }))}
            related={[
              {
                id: "C11",
                label: "事项调查",
                href: `/C11?case=${encodeURIComponent(handoff.case_id)}`,
              },
              {
                id: "C10",
                label: "运营事项",
                href: "/C10",
              },
            ]}
            timeline={timelines(workbench.data)}
          />
        ) : null}
      </StateView>
      {terminal &&
        (handoff?.status === "Cancelled" ||
          workbench.data?.case.status === "Cancelled") && (
          <StatusPanel state="waiting">当前事项或交接已撤回</StatusPanel>
        )}
      {terminal && handoff?.status === "Accepted" && (
        <StatusPanel state="waiting">他已接收当前交接，回执已经确认</StatusPanel>
      )}
      {terminal && handoff?.status === "Returned" && (
        <StatusPanel state="waiting">当前交接已经退回，请补充材料后重新提交</StatusPanel>
      )}
      {handoff && !terminal && (
        <div className="section-space">
          <Panel title="处理结果与证据">
            <label className="field">
              处理结果与证据
              <textarea
                rows={3}
                value={evidence}
                onChange={(event) => setEvidence(event.target.value)}
                placeholder="填写处理结果、证据引用或退回原因"
              />
            </label>
            <label className="field">
              处理说明
              <textarea
                rows={2}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
          </Panel>
        </div>
      )}
      {(accept.isError || returned.isError) && (
        <p role="alert" className="form-error">
          {commandError(accept.error ?? returned.error)}
        </p>
      )}
      {handoff && workbench.data && (
        <div className="section-space">
          <Panel title="当前回执通知">
            <ul className="related-links">
              {workbench.data.notifications.map((item) => (
                <li key={item.notification_id}>
                  {item.title} · {formatTime(item.created_at)}
                </li>
              ))}
              {workbench.data.notifications.length === 0 && (
                <li>当前没有本人通知</li>
              )}
            </ul>
          </Panel>
        </div>
      )}
    </>
  );
}

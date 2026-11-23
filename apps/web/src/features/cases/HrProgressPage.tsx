import { useEffect, useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  DetailScreen,
  Panel,
  StatusPanel,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import {
  commandKey,
  completeCase,
  recordCaseReceipt,
  recordHrStage,
} from "./api";
import {
  allowed,
  commandError,
  formatTime,
  StateView,
  statusText,
  timelines,
  useFirstCase,
  useWorkbench,
} from "./shared";

const screen: ScreenDefinition = {
  screen_id: "B22",
  title: "人事服务进度",
  module: "需求与价值",
  layout: "detail",
  fields: [],
  sections: [
    { id: "B21", label: "人事服务申请", href: "#B21" },
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "A01", label: "智能体中心", href: "#A01" },
  ],
  primary_action: "接收结果",
  role: "员工及人力岗位",
};

function stageLabel(stages: { stage: string; result: string }[], name: string) {
  return (
    stages.find((item) => item.stage.includes(name))?.result ?? "尚未开始"
  );
}

export function HrProgressPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const explicit = params.get("case") ?? "";
  const { caseId } = useFirstCase(api, context, "hr_service", explicit);
  const workbench = useWorkbench(api, context, caseId);
  const profile =
    workbench.data?.profile?.mode === "hr_service"
      ? workbench.data.profile
      : null;
  const [stage, setStage] = useState("主管处理");
  const [owner, setOwner] = useState(context.principal_id);
  const [result, setResult] = useState("");
  const [processRef, setProcessRef] = useState(profile?.process_ref ?? "");
  useEffect(() => {
    if (profile?.process_ref) setProcessRef(profile.process_ref);
  }, [profile?.process_ref]);
  const receiptKey = useMemo(() => commandKey("hr-receipt"), [caseId]);
  const stageKey = useMemo(() => commandKey("hr-stage"), [caseId]);
  const receive = useMutation({
    mutationFn: async () => {
      if (!workbench.data) throw new Error("当前事项尚未加载");
      const refs = [`urn:senly:cases:hr-result:${caseId}`] as [
        string,
        ...string[],
      ];
      await recordCaseReceipt(
        api,
        caseId,
        { reason: "本人接收人事服务结果", result_refs: refs },
        receiptKey,
        workbench.data.case.version,
        new AbortController().signal,
      );
      return completeCase(
        api,
        caseId,
        { reason: "人事服务结果已接收", result_refs: refs },
        commandKey("hr-complete"),
        String(Number(workbench.data.case.version) + 1),
        new AbortController().signal,
      );
    },
    onSuccess: () => navigate("/B22"),
  });
  const advance = useMutation({
    mutationFn: () =>
      recordHrStage(
        api,
        caseId,
        {
          stage,
          owner_id: owner,
          result: result.trim(),
          deadline_at: new Date(
            Date.now() + 24 * 60 * 60 * 1000,
          ).toISOString(),
          process_ref: processRef.trim() || null,
          evidence_refs: [],
        },
        stageKey,
        workbench.data?.case.version ?? "0",
        new AbortController().signal,
      ),
  });
  const fields: FieldEntry[] = profile
    ? [
        {
          name: "原流程编号",
          value: profile.process_ref ?? "尚未提交",
        },
        { name: "申请人", value: profile.applicant },
        { name: "申请类型", value: profile.request_type },
        { name: "主管处理", value: stageLabel(profile.stages, "主管") },
        { name: "人力处理", value: stageLabel(profile.stages, "人力") },
        {
          name: "预计完成",
          value: formatTime(profile.stages.at(-1)?.deadline_at),
        },
        { name: "补件要求", value: profile.supplement_request ?? "无需补充" },
        { name: "接收状态", value: statusText(profile.receipt_state) },
      ]
    : [];
  if (!caseId)
    return (
      <StatusPanel state="empty">
        <p>当前没有人事服务申请</p>
        <Link to="/B21">发起人事服务申请</Link>
      </StatusPanel>
    );
  const received = profile?.receipt_state === "Received";
  return (
    <>
      <StateView pending={workbench.isPending} error={workbench.error}>
        {workbench.data && profile ? (
          <DetailScreen
            screen={screen}
            parent={{ id: "B21", label: "人事服务申请" }}
            sections={screen.sections}
            fields={fields}
            actions={
              <div className="actions">
                <button
                  type="button"
                  className="button primary"
                  disabled={
                    received ||
                    !allowed(workbench.data, "case.receive") ||
                    receive.isPending
                  }
                  onClick={() => receive.mutate()}
                >
                  {received ? "结果已接收" : "接收结果"}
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
                id: "B21",
                label: "人事服务申请",
                href: "/B21",
              },
              { id: "A01", label: "智能体中心", href: "/A01" },
            ]}
            timeline={
              profile.stages.length > 0
                ? profile.stages.map((item) => ({
                    id: `${item.stage}-${item.at}`,
                    label: item.stage,
                    state: "completed" as const,
                    at: formatTime(item.at),
                    description: item.result,
                  }))
                : timelines(workbench.data)
            }
          />
        ) : workbench.data ? (
          <StatusPanel state="error">
            <p>当前事项不是人事服务模式</p>
            <Link to="/B21">返回人事服务申请</Link>
          </StatusPanel>
        ) : null}
      </StateView>
      {profile && !received && (
        <div className="section-space">
          <Panel title="登记原人事流程进度">
            <div className="form-grid">
              <label className="field">
                阶段
                <select
                  value={stage}
                  onChange={(event) => setStage(event.target.value)}
                >
                  <option>主管处理</option>
                  <option>人力处理</option>
                  <option>材料制作</option>
                  <option>待本人接收</option>
                </select>
              </label>
              <label className="field">
                责任人
                <input
                  value={owner}
                  onChange={(event) => setOwner(event.target.value)}
                />
              </label>
              <label className="field">
                原流程编号
                <input
                  value={processRef}
                  onChange={(event) => setProcessRef(event.target.value)}
                />
              </label>
              <label className="field full">
                当前结果
                <textarea
                  rows={2}
                  value={result}
                  onChange={(event) => setResult(event.target.value)}
                />
              </label>
            </div>
            <div className="form-actions">
              <button
                type="button"
                className="button primary"
                disabled={advance.isPending || !result.trim()}
                onClick={() => advance.mutate()}
              >
                登记进度
              </button>
            </div>
          </Panel>
        </div>
      )}
      {(receive.isError || advance.isError) && (
        <p role="alert" className="form-error">
          {commandError(receive.error ?? advance.error)}
        </p>
      )}
      {receive.isPending && <StatusPanel state="waiting">正在接收结果</StatusPanel>}
    </>
  );
}

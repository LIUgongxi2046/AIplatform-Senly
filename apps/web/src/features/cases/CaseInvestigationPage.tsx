import { useMemo } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Facts, Panel, ReviewScreen, StatusPanel } from "../../components/screen";
import type {
  FieldEntry,
  ScreenDefinition,
  SectionItem,
} from "../../components/screen";
import { commandKey, decideCase, type CaseDecisionInput } from "./api";
import {
  commandError,
  formatTime,
  readReviewForm,
  StateView,
  statusText,
  useWorkbench,
} from "./shared";

const screen: ScreenDefinition = {
  screen_id: "C11",
  title: "事项调查",
  module: "客户服务",
  layout: "review",
  fields: [],
  sections: [
    { id: "C10", label: "运营事项", href: "#C10" },
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "A01", label: "智能体中心", href: "#A01" },
    { id: "C01", label: "服务工单", href: "#C01" },
    { id: "C06", label: "会员触达", href: "#C06" },
    { id: "C13", label: "查看交接", href: "#C13" },
  ],
  primary_action: "记录调查决定",
  role: "获准业务岗位",
};

const decisionMap: Record<string, CaseDecisionInput["decision"]> = {
  确认当前记录: "confirm",
  退回补充材料: "return_materials",
  暂缓处理: "hold",
};

export function CaseInvestigationPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const caseId = params.get("case") ?? "";
  const workbench = useWorkbench(api, context, caseId);
  const key = useMemo(() => commandKey("decide"), [caseId]);
  const decision = useMutation({
    mutationFn: (input: CaseDecisionInput) =>
      decideCase(
        api,
        caseId,
        input,
        key,
        workbench.data?.case.version ?? "0",
        new AbortController().signal,
      ),
  });
  const profile =
    workbench.data?.profile?.mode === "investigation"
      ? workbench.data.profile
      : null;
  const fields: FieldEntry[] = profile
    ? [
        { name: "事项", value: workbench.data?.case.title ?? "" },
        { name: "业务编号", value: caseId },
        { name: "查询范围", value: profile.query_scope },
        { name: "数据时点", value: formatTime(profile.data_as_of) },
        { name: "调查结论", value: profile.conclusion ?? "" },
        {
          name: "处理方案",
          value: profile.selected_plan
            ? [
                profile.selected_plan,
                ...profile.plan_options.filter(
                  (option) => option !== profile.selected_plan,
                ),
              ]
            : profile.plan_options,
        },
        { name: "资源约束", value: profile.resource_constraint ?? "" },
        { name: "状态", value: statusText(workbench.data?.case.status ?? "") },
      ]
    : [];
  const related: SectionItem[] = [
    { id: "C10", label: "运营事项", href: "/C10" },
    {
      id: "C12",
      label: "新建交接",
      href: `/C12?case=${encodeURIComponent(caseId)}`,
    },
  ];
  const firstHandoff = workbench.data?.handoffs[0];
  if (firstHandoff)
    related.push({
      id: "C13",
      label: "交接回执",
      href: `/C13?handoff=${encodeURIComponent(firstHandoff.handoff_id)}&case=${encodeURIComponent(caseId)}`,
    });
  if (!caseId)
    return (
      <StatusPanel state="error">
        <p>缺少事项标识，请从运营事项进入</p>
        <Link to="/C10">返回运营事项</Link>
      </StatusPanel>
    );
  const readOnly =
    decision.isPending ||
    !workbench.data?.allowed_actions.includes("case.decide") ||
    ["Completed", "Cancelled"].includes(workbench.data?.case.status ?? "");
  return (
    <>
      <StateView pending={workbench.isPending} error={workbench.error}>
        {workbench.data && profile ? (
          <ReviewScreen
            screen={screen}
            parent={{ id: "C10", label: "运营事项" }}
            fields={fields}
            sections={screen.sections}
            related={related}
            readOnly={readOnly}
            documentSource={
              workbench.data.case.source_refs.join("、") ||
              "尚未取得业务来源依据"
            }
            documentTag={workbench.data.case.priority}
            documentTitle={workbench.data.case.title}
            onSubmit={(form) => {
              const values = readReviewForm(form);
              const next = decisionMap[values.decision];
              if (!next || !values.reason || !values.verified) return;
              decision.mutate(
                {
                  decision: next,
                  reason: values.reason,
                  verified: values.verified,
                  result_refs: [],
                  conclusion: String(values.data.get("调查结论") ?? "").trim(),
                  selected_plan: String(
                    values.data.get("处理方案") ?? "",
                  ).trim(),
                },
                {
                  onSuccess: () =>
                    navigate(`/C12?case=${encodeURIComponent(caseId)}`),
                },
              );
            }}
          />
        ) : workbench.data ? (
          <Panel title={workbench.data.case.title}>
            <Facts fields={{
              事项编号: workbench.data.case.case_id,
              责任人: workbench.data.case.owner_id,
              状态: statusText(workbench.data.case.status),
              截止时间: formatTime(workbench.data.case.deadline_at),
            }} />
            <Link to="/C10">返回运营事项</Link>
          </Panel>
        ) : null}
      </StateView>
      {workbench.data?.case.status === "Cancelled" && (
        <StatusPanel state="waiting">当前事项已撤回，不能继续记录处理决定</StatusPanel>
      )}
      {decision.isError && (
        <p role="alert" className="form-error">
          {commandError(decision.error)}
        </p>
      )}
      {decision.isPending && (
        <StatusPanel state="waiting">正在记录处理决定</StatusPanel>
      )}
      {workbench.data && (
        <p className="caption">
          当前责任人 {workbench.data.case.owner_id}；版本{" "}
          {workbench.data.case.version}；{" "}
          {firstHandoff ? (
            <ActionLink
              href={`/C13?handoff=${encodeURIComponent(firstHandoff.handoff_id)}&case=${encodeURIComponent(caseId)}`}
              label="查看交接"
              kind="text-button"
            />
          ) : null}
        </p>
      )}
    </>
  );
}

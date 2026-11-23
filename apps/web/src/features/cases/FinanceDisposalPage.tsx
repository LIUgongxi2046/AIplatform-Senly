import { useMemo } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ReviewScreen,
  StatusPanel,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import { commandKey, disposeFinance } from "./api";
import {
  commandError,
  formatTime,
  readReviewForm,
  StateView,
  statusText,
  useFirstCase,
  useWorkbench,
} from "./shared";

const screen: ScreenDefinition = {
  screen_id: "B20",
  title: "财务差异处置",
  module: "需求与价值",
  layout: "review",
  fields: [],
  sections: [
    { id: "B19", label: "财务差异核查", href: "#B19" },
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "A01", label: "智能体中心", href: "#A01" },
  ],
  primary_action: "确认核对结果",
  role: "财务及原业务岗位",
};

export function FinanceDisposalPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const explicit = params.get("case") ?? "";
  const { caseId } = useFirstCase(api, context, "finance_discrepancy", explicit);
  const workbench = useWorkbench(api, context, caseId);
  const profile =
    workbench.data?.profile?.mode === "finance_discrepancy"
      ? workbench.data.profile
      : null;
  const key = useMemo(() => commandKey("finance-disposal"), [caseId]);
  const disposal = useMutation({
    mutationFn: (input: {
      explanation: string;
      evidence_refs: string[];
      approval_ref: string;
      reason: string;
      items: { object_name: string; expected: string; boundary: string }[];
    }) =>
      disposeFinance(
        api,
        caseId,
        {
          ...input,
          items: input.items.map((item) => ({ ...item, verified: true })),
        },
        key,
        workbench.data?.case.version ?? "0",
        new AbortController().signal,
      ),
  });
  const evidence = profile
    ? profile.disposal_items
        .map((item) => `${item.object_name}：${item.expected}`)
        .join("、")
    : "";
  const fields: FieldEntry[] = profile
    ? [
        { name: "差异事项", value: workbench.data?.case.title ?? "" },
        { name: "原业务岗位", value: profile.entity },
        { name: "责任人", value: workbench.data?.case.owner_id ?? "" },
        { name: "补充凭证", value: evidence },
        {
          name: "解释",
          value: profile.disposal?.explanation ?? profile.difference_reason,
        },
        {
          name: "原审批编号",
          value: profile.original_approval_ref ?? "",
        },
        { name: "接收状态", value: statusText(profile.receipt_state) },
        { name: "当前边界", value: "本账期与源业务单据一致" },
        ...profile.disposal_items.map((item) => ({
          name: `核对：${item.object_name}`,
          value: `${item.expected}；当前边界 ${item.boundary}`,
        })),
      ]
    : [];
  if (!caseId)
    return (
      <StatusPanel state="empty">
        <p>当前没有可处置的财务差异事项</p>
        <Link to="/B19">返回财务差异核查</Link>
      </StatusPanel>
    );
  const readOnly =
    disposal.isPending ||
    !workbench.data?.allowed_actions.includes("case.dispose") ||
    ["Completed", "Cancelled"].includes(workbench.data?.case.status ?? "");
  return (
    <>
      <StateView pending={workbench.isPending} error={workbench.error}>
        {workbench.data && profile ? (
          <ReviewScreen
            screen={screen}
            parent={{ id: "B19", label: "财务差异核查" }}
            fields={fields}
            sections={screen.sections}
            readOnly={readOnly}
            documentSource={
              profile.statement_ref + " · " + profile.statement_version
            }
            documentTag={profile.period}
            documentTitle={workbench.data.case.title}
            onSubmit={(form) => {
              const values = readReviewForm(form);
              if (values.decision !== "确认当前记录" || !values.verified)
                return;
              if (!values.reason || !profile.original_approval_ref) return;
              const refs = evidence
                .split(/[,，\n、]/)
                .map((item) => item.trim())
                .filter((item) => item.length > 0);
              if (refs.length === 0) return;
              disposal.mutate(
                {
                  explanation: values.reason,
                  evidence_refs: refs,
                  approval_ref: profile.original_approval_ref,
                  reason: values.reason,
                  items: profile.disposal_items.map((item) => ({
                    object_name: item.object_name,
                    expected: item.expected,
                    boundary: item.boundary,
                  })),
                },
                {
                  onSuccess: () =>
                    navigate(`/B19?case=${encodeURIComponent(caseId)}`),
                },
              );
            }}
          />
        ) : workbench.data ? (
          <StatusPanel state="error">
            <p>当前事项不是财务差异模式</p>
            <Link to="/B19">返回财务差异核查</Link>
          </StatusPanel>
        ) : null}
      </StateView>
      {disposal.isError && (
        <p role="alert" className="form-error">
          {commandError(disposal.error)}
        </p>
      )}
      {disposal.isPending && (
        <StatusPanel state="waiting">正在确认核对结果</StatusPanel>
      )}
      <p className="caption">
        原审批 {profile?.original_approval_ref ?? "尚未取得"}；处置时间{" "}
        {formatTime(workbench.data?.case.updated_at)}
      </p>
    </>
  );
}

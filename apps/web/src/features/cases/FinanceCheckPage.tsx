import { useMemo } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  Panel,
  RecordTable,
  ReviewScreen,
  StatusPanel,
  type FieldEntry,
  type ScreenDefinition,
  type TableRow,
} from "../../components/screen";
import { commandKey, decideCase, type CaseDecisionInput } from "./api";
import {
  commandError,
  formatTime,
  readReviewForm,
  StateView,
  statusText,
  useCaseList,
  useFirstCase,
  useWorkbench,
} from "./shared";

const screen: ScreenDefinition = {
  screen_id: "B19",
  title: "财务差异核查",
  module: "需求与价值",
  layout: "review",
  fields: [],
  sections: [
    { id: "A01", label: "智能体中心", href: "#A01" },
    { id: "H01", label: "业务工作台", href: "#H01" },
  ],
  primary_action: "创建差异事项",
  role: "财务人员",
};

const decisionMap: Record<string, CaseDecisionInput["decision"]> = {
  确认当前记录: "confirm",
  退回补充材料: "return_materials",
  暂缓处理: "hold",
};

export function FinanceCheckPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const explicit = params.get("case") ?? "";
  const { caseId } = useFirstCase(api, context, "finance_discrepancy", explicit);
  const workbench = useWorkbench(api, context, caseId);
  const cases = useCaseList(api, context, {
    case_type: "finance_discrepancy",
    limit: 100,
  });
  const key = useMemo(() => commandKey("finance-check"), [caseId]);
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
    workbench.data?.profile?.mode === "finance_discrepancy"
      ? workbench.data.profile
      : null;
  const fields: FieldEntry[] = profile
    ? [
        { name: "账期", value: profile.period },
        { name: "主体", value: profile.entity },
        { name: "供应商账单", value: profile.statement_ref },
        { name: "源业务金额", value: profile.source_amount },
        { name: "账单金额", value: profile.statement_amount },
        { name: "差异", value: profile.difference_amount ?? "尚未取得" },
        { name: "差异原因", value: profile.difference_reason },
        { name: "质量检查", value: statusText(profile.quality_state) },
      ]
    : [];
  const tableRows: TableRow[] = (cases.data?.items ?? []).map((item) => ({
    cells: [
      item.title,
      item.external_case_id ?? item.case_id,
      statusText(item.status),
    ],
    record: item,
    target: "B19",
  }));
  if (!caseId)
    return (
      <StatusPanel state="empty">
        <p>当前没有财务差异事项</p>
        <Link to="/C10">从运营事项创建或选择事项</Link>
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
            parent={{ id: "B01", label: "业务场景" }}
            fields={fields}
            sections={screen.sections}
            readOnly={readOnly}
            documentSource={
              workbench.data.case.source_refs.join("、") ||
              "尚未取得原始记录"
            }
            documentTag={profile.statement_ref}
            documentTitle={profile.period + " · " + profile.entity}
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
                  quality_state:
                    next === "confirm"
                      ? "Passed"
                      : (profile?.quality_state ?? "Pending"),
                },
                {
                  onSuccess: () =>
                    navigate(`/B20?case=${encodeURIComponent(caseId)}`),
                },
              );
            }}
          />
        ) : workbench.data ? (
          <StatusPanel state="error">
            <p>当前事项不是财务差异模式</p>
            <Link to="/C10">返回运营事项</Link>
          </StatusPanel>
        ) : null}
      </StateView>
      {decision.isError && (
        <p role="alert" className="form-error">
          {commandError(decision.error)}
        </p>
      )}
      <div className="section-space">
        <Panel title="财务事项与证据">
          <StateView
            pending={cases.isPending}
            error={cases.error}
            empty={tableRows.length === 0}
          >
            <RecordTable
              columns={[
                { header: "事项" },
                { header: "原业务编号" },
                { header: "状态" },
              ]}
              rows={tableRows}
              target="B19"
              onOpen={(row) => {
                const record = row.record as { case_id?: string } | undefined;
                if (record?.case_id)
                  navigate(
                    `/B19?case=${encodeURIComponent(record.case_id)}`,
                  );
              }}
            />
          </StateView>
        </Panel>
      </div>
      <p className="caption">
        数据时点 {formatTime(cases.data?.as_of)}；差异金额由服务端按账单金额减源业务金额计算。
      </p>
    </>
  );
}

import { useEffect, useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  Panel,
  ReviewScreen,
  StatusPanel,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import {
  commandKey,
  decideCase,
  saveCaseBody,
  type CaseDecisionInput,
} from "./api";
import {
  allowed,
  commandError,
  readReviewForm,
  StateView,
  useFirstCase,
  useWorkbench,
} from "./shared";

const screen: ScreenDefinition = {
  screen_id: "B23",
  title: "法务行政材料",
  module: "需求与价值",
  layout: "review",
  fields: [],
  sections: [
    { id: "A01", label: "智能体中心", href: "#A01" },
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "B24", label: "会签与材料接收", href: "#B24" },
  ],
  primary_action: "提交专业复核",
  role: "法务行政人员",
};

const decisionMap: Record<string, CaseDecisionInput["decision"]> = {
  确认当前记录: "confirm",
  退回补充材料: "return_materials",
  暂缓处理: "hold",
};

export function LegalMaterialPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const explicit = params.get("case") ?? "";
  const { caseId } = useFirstCase(api, context, "legal_material", explicit);
  const workbench = useWorkbench(api, context, caseId);
  const profile =
    workbench.data?.profile?.mode === "legal_material"
      ? workbench.data.profile
      : null;
  const [body, setBody] = useState(profile?.body ?? "");
  useEffect(() => {
    if (profile) setBody(profile.body);
  }, [profile?.body]);
  const decisionKey = useMemo(() => commandKey("legal-review"), [caseId]);
  const bodyKey = useMemo(() => commandKey("legal-body"), [caseId]);
  const decision = useMutation({
    mutationFn: (input: CaseDecisionInput) =>
      decideCase(
        api,
        caseId,
        input,
        decisionKey,
        workbench.data?.case.version ?? "0",
        new AbortController().signal,
      ),
  });
  const save = useMutation({
    mutationFn: () =>
      saveCaseBody(
        api,
        caseId,
        { body: body.trim(), reason: "保存法务行政材料正文" },
        bodyKey,
        workbench.data?.case.version ?? "0",
        new AbortController().signal,
      ),
  });
  const fields: FieldEntry[] = profile
    ? [
        { name: "材料名称", value: profile.material_name },
        { name: "用途", value: profile.purpose },
        { name: "版本", value: profile.version },
        { name: "制度依据", value: profile.policy_basis },
        { name: "条款位置", value: profile.clauses.join("、") },
        { name: "待核查", value: profile.pending_check },
        { name: "专业责任人", value: profile.professional_owner },
        ...profile.checks.map((item) => ({
          name: item.item,
          value: `${item.location}：${item.fact}；责任 ${item.owner}`,
        })),
      ]
    : [];
  if (!caseId)
    return (
      <StatusPanel state="empty">
        <p>当前没有法务行政材料</p>
        <Link to="/C10">从运营事项选择材料</Link>
      </StatusPanel>
    );
  const readOnly =
    decision.isPending ||
    !allowed(workbench.data, "case.decide") ||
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
              profile.policy_basis + " · " + profile.version
            }
            documentTag={profile.version}
            documentTitle={profile.material_name}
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
                },
                {
                  onSuccess: () => {
                    if (next === "confirm")
                      navigate(`/B24?case=${encodeURIComponent(caseId)}`);
                  },
                },
              );
            }}
          />
        ) : workbench.data ? (
          <StatusPanel state="error">
            <p>当前事项不是法务行政材料模式</p>
            <Link to="/C10">返回运营事项</Link>
          </StatusPanel>
        ) : null}
      </StateView>
      {profile && (
        <div className="section-space">
          <Panel title="Markdown 工作空间">
            <label className="field full">
              正文
              <textarea
                className="code-editor prose-editor"
                aria-label="编辑正文"
                rows={10}
                value={body}
                onChange={(event) => setBody(event.target.value)}
              />
            </label>
            <div className="form-actions">
              <button
                type="button"
                className="button"
                disabled={save.isPending || !allowed(workbench.data, "case.update")}
                onClick={() => save.mutate()}
              >
                保存正文
              </button>
            </div>
          </Panel>
        </div>
      )}
      {(decision.isError || save.isError) && (
        <p role="alert" className="form-error">
          {commandError(decision.error ?? save.error)}
        </p>
      )}
      {decision.isPending && (
        <StatusPanel state="waiting">正在提交专业复核</StatusPanel>
      )}
    </>
  );
}

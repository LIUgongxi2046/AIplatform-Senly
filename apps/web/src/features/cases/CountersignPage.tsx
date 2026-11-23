import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ActionLink,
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
  recordCountersign,
  type CountersignDecision,
} from "./api";
import {
  allowed,
  commandError,
  formatTime,
  StateView,
  statusText,
  useFirstCase,
  useWorkbench,
} from "./shared";

const screen: ScreenDefinition = {
  screen_id: "B24",
  title: "会签与材料接收",
  module: "需求与价值",
  layout: "detail",
  fields: [],
  sections: [
    { id: "B23", label: "法务行政材料", href: "#B23" },
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "A01", label: "智能体中心", href: "#A01" },
  ],
  primary_action: "查看原流程",
  role: "法务行政及签署责任人",
};

function signatureOf(
  signatures: { role: string; decision: string; material_version: string }[],
  role: string,
) {
  return (
    [...signatures].reverse().find((item) => item.role === role)?.decision ??
    "尚未签署"
  );
}

export function CountersignPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const explicit = params.get("case") ?? "";
  const { caseId } = useFirstCase(api, context, "legal_material", explicit);
  const workbench = useWorkbench(api, context, caseId);
  const profile =
    workbench.data?.profile?.mode === "legal_material"
      ? workbench.data.profile
      : null;
  const [role, setRole] = useState(profile?.required_signers[0] ?? "法务");
  const [decision, setDecision] = useState<CountersignDecision>("Approved");
  const [evidence, setEvidence] = useState("");
  const [reason, setReason] = useState("");
  const signKey = useMemo(() => commandKey("countersign"), [caseId]);
  const sign = useMutation({
    mutationFn: () =>
      recordCountersign(
        api,
        caseId,
        {
          role,
          material_version: profile?.version ?? "",
          decision,
          evidence_refs: evidence
            .split(/[,，\n、]/)
            .map((item) => item.trim())
            .filter((item) => item.length > 0),
          reason: reason.trim(),
        },
        signKey,
        workbench.data?.case.version ?? "0",
        new AbortController().signal,
      ),
    onSuccess: () => {
      void client.invalidateQueries({
        queryKey: resourceKey(context, "case-workbench", { caseId }),
      });
    },
  });
  const receive = useMutation({
    mutationFn: async () => {
      if (!workbench.data) throw new Error("当前事项尚未加载");
      const refs = profile?.signatures.flatMap((item) => item.evidence_refs) ?? [];
      if (refs.length === 0) throw new Error("会签证据尚未齐备");
      const resultRefs = refs as [string, ...string[]];
      await recordCaseReceipt(
        api,
        caseId,
        { reason: "法务行政材料接收", result_refs: resultRefs },
        commandKey("legal-receipt"),
        workbench.data.case.version,
        new AbortController().signal,
      );
      return completeCase(
        api,
        caseId,
        { reason: "会签与材料接收完成", result_refs: resultRefs },
        commandKey("legal-complete"),
        String(Number(workbench.data.case.version) + 1),
        new AbortController().signal,
      );
    },
    onSuccess: () => navigate(`/B23?case=${encodeURIComponent(caseId)}`),
  });
  const signed =
    profile?.required_signers.every(
      (item) => signatureOf(profile.signatures, item) === "Approved",
    ) ?? false;
  const fields: FieldEntry[] = profile
    ? [
        { name: "材料版本", value: profile.version },
        { name: "法务决定", value: signatureOf(profile.signatures, "法务") },
        { name: "行政决定", value: signatureOf(profile.signatures, "行政") },
        {
          name: "原会签编号",
          value: profile.countersign_ref ?? "尚未取得",
        },
        { name: "签署状态", value: signed ? "会签通过" : "待签署" },
        {
          name: "签署责任人",
          value: profile.signatures.at(-1)?.role ?? "尚未签署",
        },
        {
          name: "接收人",
          value: profile.receiver_id ?? "尚未接收",
        },
        { name: "接收状态", value: statusText(profile.receipt_state) },
      ]
    : [];
  if (!caseId)
    return (
      <StatusPanel state="empty">
        <p>当前没有会签材料</p>
        <Link to="/B23">返回法务行政材料</Link>
      </StatusPanel>
    );
  const received = profile?.receipt_state === "Received";
  return (
    <>
      <StateView pending={workbench.isPending} error={workbench.error}>
        {workbench.data && profile ? (
          <DetailScreen
            screen={screen}
            parent={{ id: "B23", label: "法务行政材料" }}
            sections={screen.sections}
            fields={fields}
            actions={
              <div className="actions">
                <ActionLink
                  href={`/B23?case=${encodeURIComponent(caseId)}`}
                  label="查看原流程"
                  kind="button"
                />
                <button
                  type="button"
                  className="button primary"
                  disabled={
                    received ||
                    !signed ||
                    !allowed(workbench.data, "case.receive") ||
                    receive.isPending
                  }
                  onClick={() => receive.mutate()}
                >
                  {received ? "材料已接收" : "接收材料"}
                </button>
              </div>
            }
            activity={profile.signatures.map((item) => ({
              avatar: item.role.slice(0, 1),
              name: item.role,
              description: `${item.decision} · ${item.material_version} · ${formatTime(item.signed_at)}`,
            }))}
            related={[
              {
                id: "B23",
                label: "法务行政材料",
                href: `/B23?case=${encodeURIComponent(caseId)}`,
              },
              { id: "H01", label: "业务工作台", href: "/H01" },
            ]}
            timeline={profile.signatures.map((item) => ({
              id: item.signature_ref,
              label: item.role,
              state:
                item.decision === "Approved" ? ("completed" as const) : ("failed" as const),
              at: formatTime(item.signed_at),
              description: `${item.decision} · ${item.material_version}`,
            }))}
          />
        ) : workbench.data ? (
          <StatusPanel state="error">
            <p>当前事项不是法务行政材料模式</p>
            <Link to="/B23">返回法务行政材料</Link>
          </StatusPanel>
        ) : null}
      </StateView>
      {profile && !received && (
        <div className="section-space">
          <Panel title="会签与签署记录">
            <div className="form-grid">
              <label className="field">
                岗位
                <select
                  value={role}
                  onChange={(event) => setRole(event.target.value)}
                >
                  {profile.required_signers.map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                决定
                <select
                  value={decision}
                  onChange={(event) =>
                    setDecision(event.target.value as CountersignDecision)
                  }
                >
                  <option value="Approved">Approved</option>
                  <option value="Rejected">Rejected</option>
                  <option value="Returned">Returned</option>
                </select>
              </label>
              <label className="field full">
                证据
                <input
                  value={evidence}
                  onChange={(event) => setEvidence(event.target.value)}
                  placeholder="以逗号分隔的证据引用"
                />
              </label>
              <label className="field full">
                签署说明
                <textarea
                  rows={2}
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                />
              </label>
            </div>
            <div className="form-actions">
              <button
                type="button"
                className="button primary"
                disabled={
                  sign.isPending ||
                  !reason.trim() ||
                  !evidence.trim() ||
                  !allowed(workbench.data, "case.countersign")
                }
                onClick={() => sign.mutate()}
              >
                记录会签
              </button>
            </div>
          </Panel>
        </div>
      )}
      {(sign.isError || receive.isError) && (
        <p role="alert" className="form-error">
          {commandError(sign.error ?? receive.error)}
        </p>
      )}
      {receive.isPending && <StatusPanel state="waiting">正在接收材料</StatusPanel>}
    </>
  );
}

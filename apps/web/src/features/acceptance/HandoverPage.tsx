import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { Facts, Panel, StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import {
  createHandover,
  getAcceptance,
  getHandover,
  idempotencyKey,
  type SupportTerm,
} from "./api";
import { sceneTitle } from "./support";

export function HandoverPage({ context, api, params }: ScreenProps) {
  const acceptance_id = params.get("acceptance") ?? "";
  const [receiverTeam, setReceiverTeam] = useState("");
  const [assetPackage, setAssetPackage] = useState("");
  const [independentOperations, setIndependentOperations] = useState("");
  const [supportTerm, setSupportTerm] = useState<SupportTerm>("ONGOING");
  const [supportEndsAt, setSupportEndsAt] = useState("");
  const [evidenceRef, setEvidenceRef] = useState("EVI-REPORT-v1.2");
  const [handlingBasis, setHandlingBasis] = useState("");
  const [verified, setVerified] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const acceptance = useQuery({
    queryKey: resourceKey(context, "acceptance-handover", { acceptance_id }),
    queryFn: ({ signal }) => getAcceptance(api, acceptance_id, signal),
    enabled: acceptance_id !== "",
  });
  const handover = useQuery({
    queryKey: resourceKey(context, "acceptance-handover-record", { acceptance_id }),
    queryFn: ({ signal }) => getHandover(api, acceptance_id, signal),
    enabled: acceptance_id !== "",
  });
  const submit = () => {
    setError(null);
    setSaved(null);
    if (
      receiverTeam.trim() === "" ||
      assetPackage.trim() === "" ||
      independentOperations.trim() === "" ||
      handlingBasis.trim() === ""
    ) {
      setError(new Error("请填写接收团队、资料包、独立操作、证据与处理依据"));
      return;
    }
    if (supportTerm === "FIXED_TERM" && supportEndsAt.trim() === "") {
      setError(new Error("固定支持期限需要填写截止时间"));
      return;
    }
    if (!verified) {
      setError(new Error("请先核对当前对象、范围、材料版本与本次结论"));
      return;
    }
    setPending(true);
    void createHandover(
      api,
      acceptance_id,
      {
        receiver_team: receiverTeam.trim(),
        asset_package: assetPackage.trim(),
        independent_operations: independentOperations.trim(),
        support_term: supportTerm,
        support_ends_at:
          supportEndsAt.trim() === "" ? null : `${supportEndsAt}T00:00:00Z`,
        evidence_ref: evidenceRef.trim(),
        handling_basis: handlingBasis.trim(),
      },
      idempotencyKey("create-handover"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.handover_id);
        void handover.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  if (acceptance.isLoading || handover.isLoading)
    return <StatusPanel state="loading" />;
  const failed = [acceptance, handover].find((item) => item.isError);
  if (failed?.isError) return <ErrorPanel error={failed.error} />;
  if (!acceptance.data) return <StatusPanel state="loading" />;
  const current = acceptance.data;
  const existing = handover.data ?? null;
  return (
    <section aria-label="运营移交">
      <div className="grid-two">
        <Panel title="原验收登记">
          <Facts
            fields={{
              验收项目: current.name,
              关联场景: sceneTitle(current.scene_id),
              批准范围: current.approved_scope,
              当前状态: current.state_label,
              配置版本: current.config_version,
            }}
          />
        </Panel>
        <Panel title="建设场景核查条件">
          <Facts
            fields={{
              接收团队与人员: existing?.receiver_team ?? "未登记",
              资料包与版本: existing?.asset_package ?? "未登记",
              支持期限:
                existing?.support_ends_at === null
                  ? "持续支持"
                  : existing?.support_ends_at ?? "未登记",
              移交状态: existing ? existing.state_label : "未登记",
            }}
          />
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="登记运营移交">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="form-grid">
              <label className="field">
                接收团队与人员
                <input
                  value={receiverTeam}
                  onChange={(event) => setReceiverTeam(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                资料包与版本
                <input
                  value={assetPackage}
                  onChange={(event) => setAssetPackage(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                证据编号或资料位置
                <input
                  value={evidenceRef}
                  onChange={(event) => setEvidenceRef(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                支持期限
                <input
                  type="date"
                  value={supportEndsAt}
                  onChange={(event) => setSupportEndsAt(event.target.value)}
                />
              </label>
              <label className="field">
                支持方式
                <select
                  value={supportTerm}
                  onChange={(event) =>
                    setSupportTerm(event.target.value as SupportTerm)
                  }
                >
                  <option value="ONGOING">持续支持</option>
                  <option value="FIXED_TERM">固定期限</option>
                </select>
              </label>
            </div>
            <label className="field">
              独立操作及未完成项
              <textarea
                rows={3}
                value={independentOperations}
                onChange={(event) => setIndependentOperations(event.target.value)}
                required
              />
            </label>
            <label className="field">
              处理依据与后续事项
              <textarea
                rows={3}
                value={handlingBasis}
                onChange={(event) => setHandlingBasis(event.target.value)}
                required
              />
            </label>
            <label className="review-checks">
              <input
                type="checkbox"
                checked={verified}
                onChange={(event) => setVerified(event.target.checked)}
                required
              />
              已核对当前对象、范围、材料版本与本次结论
            </label>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={pending}>
                保存核查记录
              </button>
              <Link
                className="button"
                to={`/B13?scene=${encodeURIComponent(current.scene_id)}&acceptance=${encodeURIComponent(current.acceptance_id)}`}
              >
                返回验收记录
              </Link>
            </div>
          </form>
        </Panel>
      </div>
      {pending ? (
        <StatusPanel state="waiting">
          <p>正在保存移交记录</p>
        </StatusPanel>
      ) : null}
      {saved !== null ? (
        <StatusPanel state="waiting">
          <p>移交记录已保存：{saved}</p>
        </StatusPanel>
      ) : null}
      {error !== null ? <ErrorPanel error={error} /> : null}
    </section>
  );
}

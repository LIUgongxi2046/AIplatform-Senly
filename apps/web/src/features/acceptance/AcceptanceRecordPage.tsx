import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { Facts, Panel, Pill, StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import {
  getAcceptance,
  idempotencyKey,
  listItems,
  reviewAcceptance,
} from "./api";
import { REVIEW_DECISIONS, sceneTitle } from "./support";

export function AcceptanceRecordPage({ context, api, params }: ScreenProps) {
  const acceptance_id = params.get("acceptance") ?? "";
  const [decision, setDecision] = useState("通过复核");
  const [resultDiff, setResultDiff] = useState("");
  const [evidenceRef, setEvidenceRef] = useState("EVI-REPORT-v1.2");
  const [handlingBasis, setHandlingBasis] = useState("");
  const [verified, setVerified] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const acceptance = useQuery({
    queryKey: resourceKey(context, "acceptance-record", { acceptance_id }),
    queryFn: ({ signal }) => getAcceptance(api, acceptance_id, signal),
    enabled: acceptance_id !== "",
  });
  const items = useQuery({
    queryKey: resourceKey(context, "acceptance-items", { acceptance_id }),
    queryFn: ({ signal }) => listItems(api, acceptance_id, signal),
    enabled: acceptance_id !== "",
  });
  const submit = () => {
    setError(null);
    setSaved(null);
    if (resultDiff.trim() === "" || handlingBasis.trim() === "") {
      setError(new Error("请填写结果与差异说明、证据编号与处理依据"));
      return;
    }
    if (!verified) {
      setError(new Error("请先核对当前对象、范围、材料版本与本次结论"));
      return;
    }
    setPending(true);
    void reviewAcceptance(
      api,
      acceptance_id,
      {
        review_decision: decision,
        result_diff: resultDiff.trim(),
        evidence_ref: evidenceRef.trim(),
        handling_basis: handlingBasis.trim(),
        remaining_conditions:
          decision === "有条件通过" ? handlingBasis.trim() : null,
      },
      idempotencyKey("review-acceptance"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.state);
        void acceptance.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  if (acceptance.isLoading || items.isLoading) return <StatusPanel state="loading" />;
  const failed = [acceptance, items].find((item) => item.isError);
  if (failed?.isError) return <ErrorPanel error={failed.error} />;
  if (!acceptance.data || !items.data) return <StatusPanel state="loading" />;
  const current = acceptance.data;
  const itemList = items.data.items;
  const passed = itemList.filter((item) => item.requested_result === "Passed").length;
  const notRun = itemList.filter((item) => item.requested_result === "NOT_RUN").length;
  return (
    <section aria-label="验收记录">
      <div className="grid-two">
        <Panel title="原验收登记">
          <Facts
            fields={{
              验收项目: current.name,
              关联场景: sceneTitle(current.scene_id),
              批准范围: current.approved_scope,
              负责人: current.owner_name,
              配置版本: current.config_version,
              固定样本数: String(current.fixed_count),
              当前状态: current.state_label,
            }}
          />
        </Panel>
        <Panel title="建设场景核查条件">
          <Facts
            fields={{
              条件: current.expected_conditions,
              场景登记结果: itemList.length === 0 ? "未登记" : `${itemList.length} 条断言`,
              未完成项: notRun > 0 ? `${notRun} 项待执行` : "无",
              原结果通过: `${passed}`,
            }}
          />
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="登记验收记录">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="form-grid">
              <label className="field">
                复核结论
                <select
                  value={decision}
                  onChange={(event) => setDecision(event.target.value)}
                >
                  {REVIEW_DECISIONS.map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                证据编号或资料位置
                <input
                  value={evidenceRef}
                  onChange={(event) => setEvidenceRef(event.target.value)}
                  required
                />
              </label>
            </div>
            <label className="field">
              结果与差异说明
              <textarea
                rows={3}
                value={resultDiff}
                onChange={(event) => setResultDiff(event.target.value)}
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
                to={`/B25?scene=${encodeURIComponent(current.scene_id)}&acceptance=${encodeURIComponent(current.acceptance_id)}`}
              >
                逐项验收
              </Link>
              <Link
                className="button"
                to={`/B14?scene=${encodeURIComponent(current.scene_id)}&acceptance=${encodeURIComponent(current.acceptance_id)}`}
              >
                运营移交
              </Link>
              <Link className="button" to="/B11">
                返回独立验收
              </Link>
            </div>
          </form>
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="建设处理记录">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">复核结论</th>
                  <th scope="col">证据</th>
                  <th scope="col">状态</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>{current.review_decision ?? "未登记"}</td>
                  <td>{current.evidence_ref ?? "未登记"}</td>
                  <td>
                    <Pill value={current.state_label} />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
      {pending ? (
        <StatusPanel state="waiting">
          <p>正在保存核查记录</p>
        </StatusPanel>
      ) : null}
      {saved !== null ? (
        <StatusPanel state="waiting">
          <p>核查记录已保存：{saved}</p>
        </StatusPanel>
      ) : null}
      {error !== null ? <ErrorPanel error={error} /> : null}
    </section>
  );
}

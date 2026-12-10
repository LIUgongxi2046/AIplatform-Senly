import { useState } from "react";
import type {
  GoldenSampleCandidate, HarnessProfileRevision, OnlineEvalRule,
} from "@senly/contracts/governance-upgrade-v1.8.0";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { GovernanceDialog } from "../ontology/governance-shared";
import { useHarnessList, useHarnessPatch, useHarnessWrite } from "./data";
import { EmptyRow, Metric, Pill } from "./elements";

export default function EvaluationPage(props: ScreenProps) {
  const profiles = useHarnessList<HarnessProfileRevision>(props, "profiles", "HarnessProfileRevision");
  const rules = useHarnessList<OnlineEvalRule>(props, "online-evals", "OnlineEvalRule");
  const candidates = useHarnessList<GoldenSampleCandidate>(props, "golden-candidates", "GoldenSampleCandidate",
    { enabled: props.workbench === "governance" });
  const patch = useHarnessPatch(props);
  const write = useHarnessWrite(props);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<GoldenSampleCandidate | null>(null);
  if (props.workbench === "employee") return <StatusPanel state="denied" />;
  if (profiles.error) return <ErrorPanel error={profiles.error} onRead={profiles.refetch} />;
  if (rules.error) return <ErrorPanel error={rules.error} onRead={rules.refetch} />;
  if (profiles.isPending || rules.isPending) return <StatusPanel state="loading" />;
  const candidateItems = candidates.data;
  const totalUsed = rules.data.reduce((sum, rule) => sum + rule.used_tokens_today, 0);
  const passed = profiles.data.filter(profile => profile.offline_gate_status === "Passed").length;

  async function toggle(rule: OnlineEvalRule) {
    setSaving(true);
    setError(null);
    try {
      await patch<OnlineEvalRule>(`online-evals/${rule.rule_id}`, {
        enabled: !rule.enabled, expected_version: rule.version,
      }, rule.version, "OnlineEvalRule");
      await rules.refetch();
    } catch (failure) {
      setError(failure);
    } finally {
      setSaving(false);
    }
  }

  async function createRule(form: FormData) {
    setSaving(true);
    setError(null);
    try {
      await write<OnlineEvalRule>("online-evals", {
        application_id: String(form.get("application")).trim(),
        dataset_version: String(form.get("dataset")).trim(),
        sample_rate_pct: Number(form.get("rate")),
        daily_token_budget: Number(form.get("budget")),
        minimum_score: Number(form.get("threshold")),
      }, "OnlineEvalRule");
      await rules.refetch();
      setCreating(false);
    } catch (failure) {
      setError(failure);
    } finally {
      setSaving(false);
    }
  }

  async function decide(form: FormData, candidate: GoldenSampleCandidate, approved: boolean) {
    setSaving(true);
    setError(null);
    try {
      await write<GoldenSampleCandidate>(`eval/candidates/${candidate.candidate_id}/decision`, {
        expected_version: candidate.version,
        decision: approved ? "ApprovedForDataset" : "Rejected",
        expected_behavior: String(form.get("behavior")).trim(),
        reviewed_input_ref: approved ? String(form.get("input")).trim() : null,
      }, "GoldenSampleCandidate", candidate.version);
      await candidates.refetch();
      setSelected(null);
    } catch (failure) {
      setError(failure);
    } finally {
      setSaving(false);
    }
  }

  return <>
    <div className="metric-grid">
      <Metric symbol="shield-check" label="离线门禁通过" value={`${passed} / ${profiles.data.length}`} detail="发布门禁" />
      <Metric symbol="chart-no-axes-combined" label="在线抽样规则" value={rules.data.filter(rule => rule.enabled).length} detail="异步队列" />
      <Metric symbol="file-text" label="待审核脱敏样本"
        value={candidateItems?.filter(item => item.status === "SanitizedCandidate").length ?? "—"} detail="需人工批复" />
      <Metric symbol="coins" label="今日在线评估消耗" value={totalUsed.toLocaleString()} detail="Token" />
    </div>
    <div className="panel section-space">
      <div className="panel-head panel-pad"><h2>OnlineEvalRule 在线抽样与每日预算上限</h2>
        {props.workbench === "governance" && <button type="button" className="button"
          onClick={() => { setError(null); setCreating(true); }}>新增在线评估规则</button>}
      </div>
      {error !== null && !creating && !selected && <ErrorPanel error={error} />}
      <div className="table-wrap"><table>
        <thead><tr><th>规则编号</th><th>应用</th><th>抽样率</th><th>每日 Token 上限</th><th>今日已用</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>{rules.data.length === 0 && <EmptyRow columns={7} />}
          {rules.data.map(rule => <tr key={rule.rule_id}>
            <td title={rule.rule_id}>规则 #{rule.rule_id.slice(0, 8)}</td>
            <td title={rule.application_id}>应用 #{rule.application_id.slice(0, 8)}</td>
            <td>{rule.sample_rate_pct}%</td>
            <td>{rule.daily_token_budget.toLocaleString()}</td><td>{rule.used_tokens_today.toLocaleString()}</td>
            <td><Pill value={rule.enabled ? "Running" : "Paused"} /></td>
            <td><button className="button" type="button" disabled={saving || props.workbench !== "governance"}
              onClick={() => void toggle(rule)}>{rule.enabled ? "暂停抽样" : "恢复抽样"}</button></td>
          </tr>)}</tbody>
      </table></div>
    </div>
    <div className="panel panel-pad section-space">
      <div className="panel-head"><h2>低分轨迹脱敏回流审核（SanitizedCandidate）</h2></div>
      {props.workbench !== "governance" && <StatusPanel state="denied" />}
      {props.workbench === "governance" && candidates.isPending && <StatusPanel state="loading" />}
      {candidates.error && <ErrorPanel error={candidates.error} onRead={candidates.refetch} />}
      {candidateItems?.length === 0 && <StatusPanel state="empty" />}
      {candidateItems?.map(item => <div className="gov-item-card" key={item.candidate_id}>
        <div className="gov-item-head"><strong title={item.source_run_id}>来源任务 #{item.source_run_id.slice(0, 8)}（评分 {item.score}）</strong>
          <Pill value={item.status} /></div>
        {item.sanitized_confirmed && <p className="muted">脱敏已确认</p>}
        <div className="gov-code-pre">{item.sanitized_input_preview}{"\n"}目标评估集 #{item.target_dataset_id.slice(0, 8)}</div>
        <label className="field"><span>期望标准行为</span><textarea rows={2} readOnly value={item.expected_behavior} /></label>
        {item.status === "SanitizedCandidate" && item.sanitized_confirmed && <button type="button"
          className="button" onClick={() => { setError(null); setSelected(item); }}>审核脱敏样本</button>}
        {item.target_draft_revision && <p>数据集草稿修订 {item.target_draft_revision}</p>}
      </div>)}
    </div>
    {creating && <GovernanceDialog title="新增在线评估规则" onClose={() => setCreating(false)}>
      <form onSubmit={event => {
        event.preventDefault();
        void createRule(new FormData(event.currentTarget));
      }}>
        <label className="field"><span>应用编号</span><input name="application" required /></label>
        <label className="field"><span>已发布评估集修订编号</span><input name="dataset" required /></label>
        <label className="field"><span>抽样率（%）</span>
          <input name="rate" type="number" min={1} max={100} defaultValue={10} required /></label>
        <label className="field"><span>每日 Token 上限</span>
          <input name="budget" type="number" min={1000} defaultValue={10000} required /></label>
        <label className="field"><span>最低评分</span>
          <input name="threshold" type="number" min={0} max={1} step="0.0001" defaultValue={1} required /></label>
        {error !== null && <ErrorPanel error={error} operation="write" />}
        <button className="button primary" type="submit" disabled={saving}>保存规则</button>
      </form>
    </GovernanceDialog>}
    {selected && <GovernanceDialog title="审核脱敏样本" onClose={() => setSelected(null)}>
      <form onSubmit={event => {
        event.preventDefault();
        const control = (event.nativeEvent as SubmitEvent).submitter;
        if (!(control instanceof HTMLButtonElement) || !["approve", "reject"].includes(control.value)) return;
        const approved = control.value === "approve";
        const form = new FormData(event.currentTarget);
        if (approved && !String(form.get("input")).trim()) {
          event.currentTarget.querySelector<HTMLInputElement>("[name=input]")?.focus();
          return;
        }
        void decide(form, selected, approved);
      }}>
        <p>来源运行 {selected.source_run_id}</p>
        <p className="gov-code-pre">{selected.sanitized_input_preview}</p>
        <label className="field"><span>期望标准行为</span>
          <textarea name="behavior" defaultValue={selected.expected_behavior} required maxLength={2000} /></label>
        <label className="field"><span>批准使用的脱敏评估输入编号</span><input name="input" /></label>
        {error !== null && <ErrorPanel error={error} operation="write" />}
        <div className="form-actions">
          <button className="button primary" type="submit" value="approve" disabled={saving}>批准并生成新草稿</button>
          <button className="button" type="submit" value="reject" disabled={saving}>拒绝样本</button>
        </div>
      </form>
    </GovernanceDialog>}
  </>;
}

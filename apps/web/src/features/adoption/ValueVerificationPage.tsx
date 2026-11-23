import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  Facts,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import {
  confirmValueRecord,
  idempotencyKey,
  listValueRecords,
  type ValueDecision,
} from "./api";

interface VerificationForm {
  period: string;
  baseline: string;
  cost: string;
  decision: ValueDecision;
  evidence: string;
  reason: string;
  verified: boolean;
}

const EMPTY: VerificationForm = {
  period: "",
  baseline: "",
  cost: "",
  decision: "CONFIRM",
  evidence: "EVI-REPORT-v1.2",
  reason: "",
  verified: false,
};

const DECISION_LABELS: Record<ValueDecision, string> = {
  CONFIRM: "确认",
  NEED_EVIDENCE: "补充凭证",
  REJECT: "不予确认",
};

const STATE_LABELS: Record<string, string> = {
  INSUFFICIENT_EVIDENCE: "待补证据",
  OBSERVED: "已观测",
  CONFIRMED: "已确认",
  REJECTED: "不予确认",
};

export function ValueVerificationPage({ context, api }: ScreenProps) {
  const [form, setForm] = useState<VerificationForm>(EMPTY);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const records = useQuery({
    queryKey: resourceKey(context, "adoption-value-records", { limit: 50 }),
    queryFn: ({ signal }) => listValueRecords(api, { limit: 50 }, signal),
  });
  if (records.isPending) return <StatusPanel state="loading" />;
  if (records.isError) return <ErrorPanel error={records.error} />;
  const current = records.data?.items[0] ?? null;
  const update = (name: keyof VerificationForm, value: string | boolean) => {
    setForm((existing) => ({ ...existing, [name]: value }));
    setSaved(null);
  };
  const submit = () => {
    setError(null);
    setSaved(null);
    if (current === null) {
      setError(new Error("当前范围没有价值记录，无法核验"));
      return;
    }
    if (
      form.period.trim() === "" ||
      form.baseline.trim() === "" ||
      form.cost.trim() === "" ||
      form.reason.trim() === ""
    ) {
      setError(new Error("请填写核验周期、基线与对照依据、完整费用依据与处理依据"));
      return;
    }
    if (!form.verified) {
      setError(new Error("请先核对当前对象、范围、材料版本与本次结论"));
      return;
    }
    const evidence = form.evidence
      .split(/[,\n，；;]/)
      .map((item) => item.trim())
      .filter((item) => item.length > 0);
    if (evidence.length === 0) {
      setError(new Error("请至少填写一个证据编号或资料位置"));
      return;
    }
    setPending(true);
    void confirmValueRecord(
      api,
      current.resource_id,
      {
        expected_version: current.version,
        snapshot_ref: crypto.randomUUID(),
        decision: form.decision,
        reason: form.reason.trim(),
        evidence_refs: evidence,
      },
      idempotencyKey("value-confirm"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(STATE_LABELS[view.calculation_state] ?? view.calculation_state);
        setForm((existing) => ({ ...existing, reason: "", verified: false }));
        void records.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  return (
    <section aria-label="价值核验">
      <div className="grid-two">
        <Panel title="原核验资料">
          {current === null ? (
            <StatusPanel state="empty">
              <p>当前范围尚无价值记录</p>
            </StatusPanel>
          ) : (
            <Facts
              fields={{
                核验周期: `${current.definition.start_at.slice(0, 10)} 至 ${current.definition.end_at.slice(0, 10)}`,
                基线与对照依据:
                  current.definition.baseline_ref === null
                    ? "未登记"
                    : current.definition.baseline_ref,
                完整费用依据:
                  current.definition.cost_ref === null
                    ? "未登记"
                    : current.definition.cost_ref,
                归因限制: current.definition.attribution_limits,
                当前状态: STATE_LABELS[current.calculation_state] ?? current.calculation_state,
                财务确认:
                  current.finance_decision_ref === null
                    ? "待核验"
                    : current.calculation_state,
              }}
            />
          )}
        </Panel>
        <Panel title="登记价值核验">
          {current === null ? (
            <StatusPanel state="waiting">
              <p>需要先登记价值记录才能核验</p>
            </StatusPanel>
          ) : (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                submit();
              }}
            >
              <div className="form-grid">
                <label className="field">
                  核验周期
                  <input
                    value={form.period}
                    onChange={(event) => update("period", event.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  财务核验结论
                  <select
                    value={form.decision}
                    onChange={(event) =>
                      update("decision", event.target.value as ValueDecision)
                    }
                    required
                  >
                    {(
                      Object.keys(DECISION_LABELS) as ValueDecision[]
                    ).map((value) => (
                      <option key={value} value={value}>
                        {DECISION_LABELS[value]}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field full">
                  基线与对照依据
                  <textarea
                    rows={3}
                    value={form.baseline}
                    onChange={(event) => update("baseline", event.target.value)}
                    required
                  />
                </label>
                <label className="field full">
                  完整费用依据
                  <textarea
                    rows={3}
                    value={form.cost}
                    onChange={(event) => update("cost", event.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  证据编号或资料位置
                  <input
                    value={form.evidence}
                    onChange={(event) => update("evidence", event.target.value)}
                    required
                  />
                </label>
              </div>
              <label className="field">
                处理依据与后续事项
                <textarea
                  rows={3}
                  value={form.reason}
                  onChange={(event) => update("reason", event.target.value)}
                  required
                />
              </label>
              <label className="review-checks">
                <input
                  type="checkbox"
                  checked={form.verified}
                  onChange={(event) => update("verified", event.target.checked)}
                  required
                />
                已核对当前对象、范围、材料版本与本次结论
              </label>
              <div className="form-actions">
                <button type="submit" className="button primary" disabled={pending}>
                  确认核验
                </button>
              </div>
              {pending ? (
                <StatusPanel state="waiting">
                  <p>正在保存核查记录</p>
                </StatusPanel>
              ) : null}
              {saved !== null ? (
                <StatusPanel state="waiting">
                  <p>财务核验已保存：{saved}</p>
                </StatusPanel>
              ) : null}
              {error !== null ? <ErrorPanel error={error} /> : null}
            </form>
          )}
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="建设处理记录">
          {records.data?.items.length === 0 ? (
            <p>当前对象尚无新增处理记录。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">版本</th>
                    <th scope="col">状态</th>
                    <th scope="col">登记时间</th>
                  </tr>
                </thead>
                <tbody>
                  {records.data?.items.map((record) => (
                    <tr key={record.resource_id}>
                      <td>v{record.version}</td>
                      <td>
                        <Pill
                          value={
                            STATE_LABELS[record.calculation_state] ??
                            record.calculation_state
                          }
                        />
                      </td>
                      <td>{record.created_at}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </section>
  );
}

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
  createExpansionReview,
  idempotencyKey,
  listExpansionReviews,
} from "./api";

interface ExpansionForm {
  new_scope: string;
  differences: string;
  tests: string;
  budget: string;
  evidence: string;
  reason: string;
  decision: string;
  confirmed: boolean;
}

const EMPTY: ExpansionForm = {
  new_scope: "",
  differences: "",
  tests: "",
  budget: "",
  evidence: "EVI-REPORT-v1.2",
  reason: "",
  decision: "APPROVE_AFTER_VERIFICATION",
  confirmed: false,
};

const DECISION_LABELS: Record<string, string> = {
  APPROVE_AFTER_VERIFICATION: "验证后批准",
  NEED_EVIDENCE: "补充资料",
  DEFER: "暂缓",
};

export function ExpansionReviewPage({ context, api }: ScreenProps) {
  const [form, setForm] = useState<ExpansionForm>(EMPTY);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const reviews = useQuery({
    queryKey: resourceKey(context, "expansion-reviews", { limit: 50 }),
    queryFn: ({ signal }) => listExpansionReviews(api, { limit: 50 }, signal),
  });
  if (reviews.isPending) return <StatusPanel state="loading" />;
  if (reviews.isError) return <ErrorPanel error={reviews.error} />;
  const update = (name: keyof ExpansionForm, value: string | boolean) => {
    setForm((existing) => ({ ...existing, [name]: value }));
    setSaved(null);
  };
  const submit = () => {
    setError(null);
    setSaved(null);
    if (
      form.new_scope.trim() === "" ||
      form.differences.trim() === "" ||
      form.tests.trim() === "" ||
      form.budget.trim() === "" ||
      form.reason.trim() === ""
    ) {
      setError(new Error("请填写新增业务范围、与原业务的差异、新增测试与接收岗位、计划预算与处理依据"));
      return;
    }
    if (!form.confirmed) {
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
    void createExpansionReview(
      api,
      {
        new_scope: form.new_scope.trim(),
        differences: form.differences.trim(),
        tests_and_receivers: form.tests.trim(),
        budget: form.budget.trim(),
        evidence_refs: evidence,
        reason: form.reason.trim(),
        decision: form.decision,
        confirmed: true,
      },
      idempotencyKey("expansion-review"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.decision_label);
        setForm((existing) => ({ ...existing, reason: "", confirmed: false }));
        void reviews.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  return (
    <section aria-label="跨域扩展评审">
      <div className="grid-two">
        <Panel title="原场景范围">
          <Facts
            fields={{
              当前对象: "门店经营日报",
              原范围: "广东 128 家门店",
              复用资产: "经营指标与门店对象",
              准入决定: "验证后批准、补充资料、暂缓",
            }}
          />
        </Panel>
        <Panel title="已登记扩展评审">
          {reviews.data?.items.length === 0 ? (
            <p>当前对象尚无扩展评审记录。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">新增范围</th>
                    <th scope="col">计划预算</th>
                    <th scope="col">决定</th>
                  </tr>
                </thead>
                <tbody>
                  {reviews.data?.items.map((review) => (
                    <tr key={review.expansion_review_id}>
                      <td>{review.new_scope}</td>
                      <td>¥{review.budget}</td>
                      <td>
                        <Pill value={review.decision_label} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="登记跨域扩展评审">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="form-grid">
              <label className="field">
                新增业务范围
                <input
                  value={form.new_scope}
                  onChange={(event) => update("new_scope", event.target.value)}
                  required
                />
              </label>
              <label className="field">
                计划预算（元）
                <input
                  type="number"
                  min={0}
                  step="0.01"
                  value={form.budget}
                  onChange={(event) => update("budget", event.target.value)}
                  required
                />
              </label>
              <label className="field full">
                与原业务的差异
                <textarea
                  rows={3}
                  value={form.differences}
                  onChange={(event) => update("differences", event.target.value)}
                  required
                />
              </label>
              <label className="field full">
                新增测试与接收岗位
                <textarea
                  rows={3}
                  value={form.tests}
                  onChange={(event) => update("tests", event.target.value)}
                  required
                />
              </label>
              <label className="field">
                准入决定
                <select
                  value={form.decision}
                  onChange={(event) => update("decision", event.target.value)}
                  required
                >
                  {Object.keys(DECISION_LABELS).map((value) => (
                    <option key={value} value={value}>
                      {DECISION_LABELS[value]}
                    </option>
                  ))}
                </select>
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
                checked={form.confirmed}
                onChange={(event) => update("confirmed", event.target.checked)}
                required
              />
              已核对当前对象、范围、材料版本与本次结论
            </label>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={pending}>
                提交评审
              </button>
            </div>
            {pending ? (
              <StatusPanel state="waiting">
                <p>正在保存扩展评审申请</p>
              </StatusPanel>
            ) : null}
            {saved !== null ? (
              <StatusPanel state="waiting">
                <p>扩展评审已登记：{saved}</p>
              </StatusPanel>
            ) : null}
            {error !== null ? <ErrorPanel error={error} /> : null}
          </form>
        </Panel>
      </div>
    </section>
  );
}

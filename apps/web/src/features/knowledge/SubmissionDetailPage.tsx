import { useState } from "react";
import type { FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { getReview, getSubmission, reviewSubmission, withdrawSubmission } from "./api";
import {
  AccessBand,
  formatDate,
  formatMoment,
  K7,
  MarkdownBody,
  newKey,
  submissionStatusLabel,
  useLoad,
} from "./common";

function SubmissionDetail({
  api,
  params,
  review,
}: ScreenProps & { review: boolean }) {
  const submissionId = params.get("submission");
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const data = useLoad(
    (signal) => {
      if (!submissionId) return Promise.reject(new Error("缺少上报编号"));
      return review
        ? getReview(api, submissionId, signal)
        : getSubmission(api, submissionId, signal);
    },
    [api, submissionId, review, refresh],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const submission = data.data;

  async function submitReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!submissionId) return;
    const form = new FormData(event.currentTarget);
    setSaving(true);
    setError(null);
    try {
      await reviewSubmission(
        api,
        submissionId,
        {
          snapshot_version: submission.snapshot_version,
          decision: String(form.get("decision")) === "return" ? "return" : "approve",
          reason: String(form.get("reason") ?? "").trim(),
          evidence_refs: [`knowledge-check:${submissionId}`],
        },
        newKey("knowledge-review"),
        new AbortController().signal,
      );
      setMessage("审核决定已保存");
      setRefresh((value) => value + 1);
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  async function withdraw() {
    if (!submissionId) return;
    setSaving(true);
    setError(null);
    try {
      await withdrawSubmission(
        api,
        submissionId,
        {
          snapshot_version: submission.snapshot_version,
          reason: "资料尚未齐备，撤回后补充",
        },
        newKey("knowledge-withdraw"),
        new AbortController().signal,
      );
      setMessage("上报已撤回，原提交记录保留");
      setRefresh((value) => value + 1);
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  return (
    <K7>
      <PageHead
        title={submission.title}
        actions={
          <ActionLink
            href={`#${review ? "K20" : "K15"}`}
            label={review ? "返回审核列表" : "返回我的上报"}
          />
        }
      />
      <AccessBand
        icon={<Icon name="shield-check" />}
        title={`${submission.submission_id} · 固定 r${submission.snapshot_version}`}
        detail={`${submission.submitted_by_name} · ${submission.department_label} · ${formatMoment(submission.submitted_at)}`}
        pill={<Pill value={submissionStatusLabel(submission.status)} />}
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      {error ? <ErrorPanel error={error} /> : null}
      <div className="k7-detail-layout">
        <section>
          <Panel title={`提交正文 · r${submission.snapshot_version}`}>
            <MarkdownBody body={submission.body} />
          </Panel>
          <Panel title="来源与建议范围">
            <dl className="facts">
              {[
                ["来源", submission.source_name],
                ["来源版本", submission.source_version],
                ["位置", submission.source_locator],
                ["复用场景", submission.purpose],
                ["建议查阅", submission.audience],
                ["有效期", `${formatDate(submission.effective_from)} 至 ${formatDate(submission.effective_until)}`],
              ].map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </Panel>
        </section>
        <aside className="k7-aside">
          <Panel title="审核处理">
            {review && submission.status === "pending" ? (
              <form onSubmit={submitReview}>
                <label className="field">
                  审核决定
                  <select name="decision">
                    <option value="approve">通过并入库</option>
                    <option value="return">退回修改</option>
                  </select>
                </label>
                <label className="field">
                  审核意见
                  <textarea
                    name="reason"
                    rows={5}
                    required
                    placeholder="记录已核对的内容，或需要补充的具体材料"
                  />
                </label>
                <label className="review-checks">
                  <input name="confirmed" type="checkbox" required /> 已核对提交版本、来源和建议查阅范围
                </label>
                <div className="form-actions">
                  <button type="submit" className="button primary" disabled={saving}>
                    提交审核决定
                  </button>
                </div>
              </form>
            ) : (
              <dl className="facts">
                {submission.review_decision ? (
                  <>
                    <div>
                      <dt>审核人</dt>
                      <dd>{submission.reviewer_id ?? "未记录"}</dd>
                    </div>
                    <div>
                      <dt>审核时间</dt>
                      <dd>{formatMoment(submission.reviewed_at)}</dd>
                    </div>
                    <div>
                      <dt>决定</dt>
                      <dd>
                        {submission.review_decision === "approve" ? "通过入库" : "退回修改"}
                      </dd>
                    </div>
                    <div>
                      <dt>审核意见</dt>
                      <dd>{submission.review_reason ?? "未记录"}</dd>
                    </div>
                  </>
                ) : (
                  <p>等待知识审核人核对提交版本。</p>
                )}
              </dl>
            )}
          </Panel>
          {submission.status === "approved" && submission.published_doc_id ? (
            <Panel title="企业入库记录">
              <dl className="facts">
                <div>
                  <dt>企业知识</dt>
                  <dd>{submission.published_doc_id}</dd>
                </div>
                <div>
                  <dt>发布版本</dt>
                  <dd>r{submission.published_version}</dd>
                </div>
              </dl>
              <ActionLink
                href={`#K19?document=${encodeURIComponent(submission.published_doc_id)}`}
                label="查看企业发布正文"
                kind="button primary"
              />
            </Panel>
          ) : null}
          {!review ? (
            <Panel title="个人工作副本">
              <p>个人工作副本可继续编辑，当前提交版本保持不变。</p>
              <ActionLink
                href={`#K17?personal=${encodeURIComponent(submission.doc_id)}`}
                label="打开个人知识"
              />
              {submission.status === "pending" ? (
                <button
                  type="button"
                  className="button"
                  disabled={saving}
                  onClick={() => void withdraw()}
                >
                  撤回上报
                </button>
              ) : null}
            </Panel>
          ) : null}
          <Panel title="处理进度">
            <div className="k7-timeline">
              {submission.events.map((event, position) => (
                <article key={`${event.occurred_at}-${position}`}>
                  <strong>{event.action}</strong>
                  <p>{event.detail}</p>
                  <small>
                    {event.actor_name} · {formatMoment(event.occurred_at)}
                  </small>
                </article>
              ))}
            </div>
          </Panel>
        </aside>
      </div>
    </K7>
  );
}

export function SubmissionDetailPage(props: ScreenProps) {
  return <SubmissionDetail {...props} review={false} />;
}

export function ReviewDetailPage(props: ScreenProps) {
  return <SubmissionDetail {...props} review />;
}

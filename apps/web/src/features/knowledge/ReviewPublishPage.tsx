import { useState } from "react";
import type { FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { getDocument, submitDocument } from "./api";
import {
  documentStatusLabel,
  formatMoment,
  K7,
  MarkdownBody,
  newKey,
  openScreen,
  useLoad,
} from "./common";

export function ReviewPublishPage({ api, params }: ScreenProps) {
  const documentId = params.get("document");
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const data = useLoad(
    (signal) => {
      if (!documentId) return Promise.reject(new Error("缺少资料编号"));
      return getDocument(api, documentId, signal);
    },
    [api, documentId, refresh],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const document = data.data;
  const canSubmit = document.can_edit && ["Draft", "Rejected"].includes(document.status);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!documentId) return;
    const form = new FormData(event.currentTarget);
    setSaving(true);
    setError(null);
    try {
      await submitDocument(
        api,
        documentId,
        {
          doc_version: document.doc_version,
          audience: String(form.get("audience") ?? "company"),
          effective_from: String(form.get("effective_from") ?? ""),
          effective_until: String(form.get("effective_until") ?? ""),
          purpose: String(form.get("purpose") ?? "").trim(),
        },
        newKey("knowledge-submit"),
        new AbortController().signal,
      );
      setMessage("当前草稿已提交审核，固定提交版本等待复核");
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
        title="审核发布"
        actions={<ActionLink href="#K04" label="资料详情" />}
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      {error ? <ErrorPanel error={error} /> : null}
      <div className="review-layout">
        <section>
          <Panel title="本次审核对象">
            <dl className="facts">
              {[
                ["资料", document.title],
                ["文档编号", document.doc_id],
                ["拟发布版本", `r${document.doc_version}`],
                ["当前状态", documentStatusLabel(document.status)],
                ["提交人", document.owner_name],
                ["组织范围", document.department_label],
                ["允许岗位", document.allowed_roles],
                ["有效期", `${formatMoment(document.valid_from)} 至 ${formatMoment(document.valid_until)}`],
              ].map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </Panel>
          <Panel title="正文预览">
            <MarkdownBody body={document.body} />
          </Panel>
        </section>
        <section>
          <Panel
            title="审核与发布"
            action={<Pill value={documentStatusLabel(document.status)} />}
          >
            {document.status === "Submitted" && document.submission_id ? (
              <div>
                <p>当前提交版本已固定，等待知识审核人核对正文、来源与授权范围。</p>
                <ActionLink
                  href={`#K21?submission=${encodeURIComponent(document.submission_id)}`}
                  label="查看提交版本"
                />
              </div>
            ) : canSubmit ? (
              <form onSubmit={submit}>
                <div className="form-grid">
                  <label className="field">
                    审核决定
                    <select name="audience" defaultValue="company">
                      <option value="company">企业内部</option>
                      <option value="business">业务部门</option>
                      <option value="developer">开发部门</option>
                    </select>
                  </label>
                  <label className="field">
                    生效日期
                    <input name="effective_from" type="date" defaultValue="2026-11-01" required />
                  </label>
                  <label className="field">
                    有效期限
                    <input name="effective_until" type="date" defaultValue="2027-10-31" required />
                  </label>
                  <label className="field full">
                    处理依据
                    <textarea
                      name="purpose"
                      rows={3}
                      required
                      defaultValue="供运营岗位复用当前核对方法"
                    />
                  </label>
                </div>
                <label className="review-checks">
                  <input type="checkbox" required /> 已核对本次草稿、来源记录与组织范围
                </label>
                <div className="form-actions">
                  <button type="submit" className="button primary" disabled={saving}>
                    提交审核
                  </button>
                  <ActionLink href="#K11" label="编辑资料" />
                </div>
              </form>
            ) : (
              <p>当前资料没有可提交的新草稿，发布版本保持原样。</p>
            )}
          </Panel>
          <Panel title="当前发布版本">
            {document.published_version ? (
              <>
                <dl className="facts">
                  <div>
                    <dt>发布版本</dt>
                    <dd>r{document.published_version}</dd>
                  </div>
                  <div>
                    <dt>发布时间</dt>
                    <dd>{formatMoment(document.published_at)}</dd>
                  </div>
                  <div>
                    <dt>索引状态</dt>
                    <dd>{document.index_state}</dd>
                  </div>
                </dl>
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    openScreen("K19", {
                      document: document.doc_id,
                      version: document.published_version,
                    })
                  }
                >
                  查看原发布正文
                </button>
              </>
            ) : (
              <p>尚无发布版本。</p>
            )}
          </Panel>
          <Panel title="发布后续">
            <p>新版本发布后重建索引，检索结果才能使用该版本。历史引用继续指向其原文快照。</p>
            <ActionLink
              href={`#K09?document=${encodeURIComponent(document.doc_id)}`}
              label="分段与索引"
              kind="text-button"
            />
          </Panel>
        </section>
      </div>
    </K7>
  );
}

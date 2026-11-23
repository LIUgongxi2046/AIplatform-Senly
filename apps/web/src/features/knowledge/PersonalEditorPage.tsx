import { useState } from "react";
import type { FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { createDocument, getDocument, listVersions, submitDocument, updateDocument } from "./api";
import type { DocumentView } from "./api";
import {
  AccessBand,
  documentStatusLabel,
  formatMoment,
  K7,
  MarkdownBody,
  newKey,
  openScreen,
  submissionStatusLabel,
  useLoad,
} from "./common";

const emptyDocument = {
  title: "",
  category: "经营复核",
  tags: "日报, 跨日退款",
  source_name: "经营指标口径",
  source_version: "v2.4",
  source_locator: "净额与跨日退款",
  body: "# 经营日报人工补录要点\n\n## 核对顺序\n\n核对门店、营业日与来源批次。",
};

export function PersonalEditorPage({ api, params }: ScreenProps) {
  const documentId = params.get("personal");
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState(emptyDocument);
  const [preview, setPreview] = useState(false);
  const data = useLoad(
    (signal) => {
      if (!documentId) return Promise.resolve(null);
      return Promise.all([
        getDocument(api, documentId, signal),
        listVersions(api, documentId, signal),
      ]);
    },
    [api, documentId, refresh],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const loaded = data.data;
  const document: DocumentView | null = loaded ? loaded[0] : null;
  const versions = loaded ? loaded[1].items : [];
  const values = document
    ? {
        title: draft.title || document.title,
        category: draft.category || document.category,
        tags: draft.tags || document.tags.join(", "),
        source_name: draft.source_name || document.source_name,
        source_version: draft.source_version || document.source_version,
        source_locator: draft.source_locator || document.source_locator,
        body: draft.body || document.body,
      }
    : draft;

  function change(name: keyof typeof emptyDocument, value: string) {
    setDraft((current) => ({ ...current, [name]: value }));
  }

  async function save(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    setSaving(true);
    setError(null);
    try {
      if (!document) {
        const created = await createDocument(
          api,
          {
            scope: "PERSONAL",
            title: values.title,
            category: values.category,
            body: values.body,
            folder: "经营分析",
            tags: values.tags.split(/[,，]/).map((item) => item.trim()).filter(Boolean),
            owner_name: "李晓晴",
            source_name: values.source_name,
            source_version: values.source_version,
            source_locator: values.source_locator,
          },
          newKey("knowledge-create"),
          new AbortController().signal,
        );
        setMessage("个人修订已保存");
        openScreen("K17", { personal: created.doc_id });
        return;
      }
      const updated = await updateDocument(
        api,
        document.doc_id,
        {
          doc_version: document.doc_version,
          title: values.title,
          category: values.category,
          body: values.body,
          folder: document.folder,
          tags: values.tags.split(/[,，]/).map((item) => item.trim()).filter(Boolean),
          source_name: values.source_name,
          source_version: values.source_version,
          source_locator: values.source_locator,
          reason: "保存个人修订",
        },
        newKey("knowledge-save"),
        new AbortController().signal,
      );
      setMessage(`个人修订 r${updated.doc_version} 已保存`);
      setDraft(emptyDocument);
      setRefresh((value) => value + 1);
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  async function submit() {
    if (!document) return;
    setSaving(true);
    setError(null);
    try {
      await submitDocument(
        api,
        document.doc_id,
        {
          doc_version: document.doc_version,
          audience: "company",
          effective_from: "2026-11-01",
          effective_until: "2027-10-31",
          purpose: "供运营岗位复用核对方法",
        },
        newKey("knowledge-submit"),
        new AbortController().signal,
      );
      setMessage("已提交固定版本，等待知识审核");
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
        title={document ? document.title : "新建个人知识"}
        actions={
          <>
            <ActionLink href="#K01" label="返回我的知识" />
            <button
              type="button"
              className="button primary"
              disabled={saving}
              onClick={() => void submit()}
            >
              上报企业知识
            </button>
            <button
              type="button"
              className="button"
              onClick={() => {
                const url = URL.createObjectURL(
                  new Blob([values.body], { type: "text/markdown" }),
                );
                const anchor = window.document.createElement("a");
                anchor.href = url;
                anchor.download = `${values.title}.md`;
                anchor.click();
                URL.revokeObjectURL(url);
              }}
            >
              导出 Markdown
            </button>
          </>
        }
      />
      <AccessBand
        icon={<Icon name="file-text" />}
        title={document ? `个人知识 · 仅 ${document.owner_name} 可编辑` : "新建个人知识"}
        detail={
          document
            ? `${document.doc_id} · r${document.doc_version} · 已保存 ${formatMoment(document.updated_at)}`
            : "个人修订、提交快照和企业发布版本相互独立"
        }
        pill={
          <Pill
            value={
              document
                ? documentStatusLabel(document.status)
                : "个人草稿"
            }
          />
        }
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      {error ? <ErrorPanel error={error} /> : null}
      <div className="k7-editor-layout">
        <section className="panel panel-pad">
          <form onSubmit={(event) => void save(event)}>
            <div className="form-grid">
              {[
                ["知识标题", "title"],
                ["主题分类", "category"],
                ["标签", "tags"],
                ["来源名称", "source_name"],
                ["来源版本", "source_version"],
                ["来源位置", "source_locator"],
              ].map(([label, name]) => (
                <label key={name} className="field">
                  {label}
                  <input
                    name={name}
                    value={values[name as keyof typeof emptyDocument]}
                    required={name === "title" || name === "category"}
                    onChange={(event) =>
                      change(name as keyof typeof emptyDocument, event.target.value)
                    }
                  />
                </label>
              ))}
            </div>
            <label className="field k7-body-field">
              知识正文
              <textarea
                name="body"
                rows={20}
                required
                value={values.body}
                onChange={(event) => change("body", event.target.value)}
              />
            </label>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={saving}>
                保存个人修订
              </button>
              <button
                type="button"
                className="button"
                onClick={() => setPreview((value) => !value)}
              >
                预览正文
              </button>
            </div>
          </form>
          {preview ? <MarkdownBody body={values.body} /> : null}
        </section>
        <aside className="k7-aside">
          <Panel title="当前资料">
            <dl className="facts">
              <div>
                <dt>所有者</dt>
                <dd>{document?.owner_name ?? "当前员工"}</dd>
              </div>
              <div>
                <dt>可见范围</dt>
                <dd>仅本人</dd>
              </div>
              <div>
                <dt>当前修订</dt>
                <dd>r{document?.doc_version ?? "1"}</dd>
              </div>
              <div>
                <dt>企业入库</dt>
                <dd>
                  {document?.published_version
                    ? `r${document.published_version}`
                    : "尚未入库"}
                </dd>
              </div>
            </dl>
          </Panel>
          <Panel title="修订记录">
            <div className="k7-timeline">
              {versions.length === 0 ? (
                <p>保存个人修订后显示版本记录。</p>
              ) : (
                versions.slice(0, 5).map((version) => (
                  <article key={version.doc_version}>
                    <strong>
                      r{version.doc_version} · {version.created_by}
                    </strong>
                    <p>{version.reason}</p>
                    <small>{formatMoment(version.created_at)}</small>
                    <button type="button" className="text-button">
                      查看该版
                    </button>
                  </article>
                ))
              )}
            </div>
          </Panel>
          <Panel title="上报后可见范围">
            <p>审核人仅查看已提交的固定版本。个人后续修改、未提交笔记和其他个人资料保持私有。</p>
          </Panel>
          {document?.submission_id ? (
            <Panel title="提交记录">
              <Pill value={submissionStatusLabel("pending")} />
              <ActionLink
                href={`#K18?submission=${encodeURIComponent(document.submission_id)}`}
                label="查看提交版本"
              />
            </Panel>
          ) : null}
        </aside>
      </div>
    </K7>
  );
}

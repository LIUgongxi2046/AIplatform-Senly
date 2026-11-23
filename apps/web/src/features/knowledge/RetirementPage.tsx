import { useState } from "react";
import type { FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  getDocument,
  listReferences,
  removeDocument,
  restoreDocument,
  revokeDocument,
} from "./api";
import {
  documentStatusLabel,
  K7,
  newKey,
  useLoad,
} from "./common";

export function RetirementPage({ api, params }: ScreenProps) {
  const documentId = params.get("document");
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const data = useLoad(
    (signal) => {
      if (!documentId) return Promise.reject(new Error("缺少资料编号"));
      return Promise.all([
        getDocument(api, documentId, signal),
        listReferences(api, documentId, signal).catch(() => ({ items: [], as_of: "" })),
      ]);
    },
    [api, documentId, refresh],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [document, references] = data.data;
  const readOnly = !document.can_publish;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!documentId) return;
    const form = new FormData(event.currentTarget);
    const operation = String(form.get("operation") ?? "revoke");
    const reason = String(form.get("reason") ?? "").trim();
    setSaving(true);
    setError(null);
    try {
      if (operation === "remove") {
        await removeDocument(
          api,
          documentId,
          { doc_version: document.doc_version, reason },
          newKey("knowledge-remove"),
          new AbortController().signal,
        );
        setMessage("原文已删除，保留删除元数据与传播回执");
      } else {
        await revokeDocument(
          api,
          documentId,
          { doc_version: document.doc_version, reason },
          newKey("knowledge-revoke"),
          new AbortController().signal,
        );
        setMessage("资料已停用，新检索不再返回其内容");
      }
      setRefresh((value) => value + 1);
    } catch (reasonValue) {
      setError(reasonValue);
    } finally {
      setSaving(false);
    }
  }

  async function restore() {
    if (!documentId) return;
    setSaving(true);
    setError(null);
    try {
      await restoreDocument(
        api,
        documentId,
        { doc_version: document.doc_version, reason: "来源授权恢复，重新启用发布版本" },
        newKey("knowledge-restore"),
        new AbortController().signal,
      );
      setMessage("资料已恢复发布，检索可继续使用当前版本");
      setRefresh((value) => value + 1);
    } catch (reasonValue) {
      setError(reasonValue);
    } finally {
      setSaving(false);
    }
  }

  return (
    <K7>
      <PageHead
        title="停用与删除"
        actions={<ActionLink href="#K04" label="资料详情" />}
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      {error ? <ErrorPanel error={error} /> : null}
      <div className="configuration">
        <section className="panel panel-pad">
          <h2>{document.status === "Revoked" ? "资料已停用" : "停用知识资料"}</h2>
          <p>停用后立即退出当前检索；已生成的引用保留来源版本，供授权人员核查。</p>
          <dl className="facts">
            {[
              ["资料", document.title],
              ["文档编号", document.doc_id],
              ["当前状态", documentStatusLabel(document.status)],
              ["已发布版本", document.published_version ? `r${document.published_version}` : "无"],
              ["引用记录", `${references.items.length} 条`],
              ["历史版本", `r${document.doc_version}`],
            ].map(([name, value]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {document.status === "Deleted" ? (
            <p>原文已删除，只保留允许保存的删除元数据，不能恢复原文。</p>
          ) : document.status === "Revoked" ? (
            <div className="form-actions">
              <button
                type="button"
                className="button primary"
                disabled={saving || readOnly}
                onClick={() => void restore()}
              >
                恢复发布版本
              </button>
              <ActionLink href="#K08" label="查看历史版本" />
            </div>
          ) : (
            <form onSubmit={submit}>
              <label className="field">
                操作类型
                <select name="operation" defaultValue="revoke">
                  <option value="revoke">停用</option>
                  <option value="remove">删除</option>
                </select>
              </label>
              <label className="field">
                停用原因
                <textarea name="reason" rows={3} required placeholder="记录停用原因和后续责任人" />
              </label>
              <label className="review-checks">
                <input type="checkbox" required /> 已核查依赖应用和历史引用
              </label>
              <div className="form-actions">
                <button type="submit" className="button primary" disabled={saving || readOnly}>
                  确认操作
                </button>
                <ActionLink href="#K08" label="查看历史版本" />
                <ActionLink href="#K11" label="知识工作空间" />
              </div>
            </form>
          )}
        </section>
        <aside>
          <Panel title="历史证据">
            <p>停用与文档删除分别记录。移动到回收站时，同样停止新检索，原版本证据保持可追溯。</p>
            <ActionLink href="#K08" label="查看历史版本" />
            <ActionLink href="#K11" label="知识工作空间" />
          </Panel>
          <Panel title="传播回执">
            {references.items.length === 0 ? (
              <p>当前没有已登记的引用记录。</p>
            ) : (
              references.items.slice(0, 5).map((item) => (
                <div key={item.reference_id} className="studio-row">
                  <span>{item.locator}</span>
                  <Pill value={item.authorized ? "当前可访问" : "已受限"} />
                </div>
              ))
            )}
          </Panel>
        </aside>
      </div>
    </K7>
  );
}

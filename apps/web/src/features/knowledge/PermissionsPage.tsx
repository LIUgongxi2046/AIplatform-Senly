import { useState } from "react";
import type { FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { getDocument, getPermissions, updatePermissions } from "./api";
import {
  formatDate,
  K7,
  newKey,
  openScreen,
  useLoad,
} from "./common";

function iso(value: FormDataEntryValue | null): string | null {
  const text = String(value ?? "").trim();
  if (!text) return null;
  return new Date(`${text}T00:00:00Z`).toISOString();
}

export function PermissionsPage({ api, params }: ScreenProps) {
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
        getPermissions(api, documentId, signal),
      ]);
    },
    [api, documentId, refresh],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [document, permissions] = data.data;
  const readOnly = !document.can_publish;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!documentId) return;
    const form = new FormData(event.currentTarget);
    setSaving(true);
    setError(null);
    try {
      await updatePermissions(
        api,
        documentId,
        {
          doc_version: permissions.doc_version,
          organization_scope: String(form.get("scope") ?? ""),
          allowed_roles: String(form.get("roles") ?? ""),
          source_file: String(form.get("source_file") ?? ""),
          license: String(form.get("license") ?? ""),
          valid_from: iso(form.get("valid_from")),
          valid_until: iso(form.get("valid_until")),
          search_enabled: form.get("search") === "on",
          download_enabled: form.get("download") === "on",
        },
        newKey("knowledge-permissions"),
        new AbortController().signal,
      );
      setMessage("权限草稿已保存，需重新审核发布");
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
        title="资料权限与生效"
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
          <h2>草稿权限与生效范围</h2>
          <p className="caption">权限变更随新版本审核发布；当前已发布版本保持原授权记录。</p>
          <form onSubmit={submit}>
            <div className="form-grid">
              <label className="field">
                组织范围
                <input name="scope" defaultValue={permissions.organization_scope} required readOnly={readOnly} />
              </label>
              <label className="field">
                允许的岗位
                <input name="roles" defaultValue={permissions.allowed_roles} required readOnly={readOnly} />
              </label>
              <label className="field">
                资料责任人
                <input value={permissions.owner_name} readOnly />
              </label>
              <label className="field">
                来源编号
                <input value={document.doc_id} readOnly />
              </label>
              <label className="field">
                生效日期
                <input
                  name="valid_from"
                  type="date"
                  defaultValue={formatDate(permissions.valid_from)}
                  required
                  readOnly={readOnly}
                />
              </label>
              <label className="field">
                有效期限
                <input
                  name="valid_until"
                  type="date"
                  defaultValue={formatDate(permissions.valid_until)}
                  required
                  readOnly={readOnly}
                />
              </label>
              <label className="field">
                使用许可
                <input name="license" defaultValue={permissions.license} required readOnly={readOnly} />
              </label>
              <label className="field">
                来源文件
                <input
                  name="source_file"
                  defaultValue={permissions.source_file}
                  required
                  readOnly={readOnly}
                />
              </label>
              <label className="review-checks">
                <input
                  type="checkbox"
                  name="search"
                  defaultChecked={permissions.search_enabled}
                  disabled={readOnly}
                />{" "}
                允许在授权范围内检索
              </label>
              <label className="review-checks">
                <input
                  type="checkbox"
                  name="download"
                  defaultChecked={permissions.download_enabled}
                  disabled={readOnly}
                />{" "}
                允许在授权范围内下载
              </label>
            </div>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={saving || readOnly}>
                保存权限草稿
              </button>
              <ActionLink href="#K06" label="审核与发布" />
              <ActionLink href="#K08" label="查看版本与引用" />
            </div>
          </form>
        </section>
        <aside>
          <Panel
            title="当前发布记录"
            action={<Pill value={document.published_version ? `r${document.published_version}` : "尚未发布"} />}
          >
            <dl className="facts">
              <div>
                <dt>文档编号</dt>
                <dd>{document.doc_id}</dd>
              </div>
              <div>
                <dt>当前版本</dt>
                <dd>r{document.doc_version}</dd>
              </div>
              <div>
                <dt>资料责任人</dt>
                <dd>{document.owner_name}</dd>
              </div>
              <div>
                <dt>组织范围</dt>
                <dd>{document.department_label}</dd>
              </div>
            </dl>
          </Panel>
          <Panel title="更改影响">
            <p>组织、岗位、生效时间或正文发生变化后，原审核记录失效，需要重新提交。</p>
            <ActionLink href="#K08" label="查看版本与引用" kind="text-button" />
            <button
              type="button"
              className="button"
              onClick={() => openScreen("K08", { document: document.doc_id })}
            >
              查看版本与引用
            </button>
          </Panel>
        </aside>
      </div>
    </K7>
  );
}

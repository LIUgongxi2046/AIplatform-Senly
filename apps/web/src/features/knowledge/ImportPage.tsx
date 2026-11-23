import { useState } from "react";
import type { ChangeEvent, FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { createImport, listImports } from "./api";
import type { ImportView } from "./api";
import { formatMoment, K7, newKey, openScreen, useLoad } from "./common";

const mediaTypes: Record<string, string> = {
  md: "text/markdown",
  txt: "text/plain",
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
};

async function readText(file: File): Promise<string> {
  return await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(new Error("文件读取失败"));
    reader.readAsText(file);
  });
}

async function fileBase64(file: File): Promise<string> {
  return await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result ?? "");
      resolve(result.includes(",") ? (result.split(",", 2)[1] ?? "") : result);
    };
    reader.onerror = () => reject(new Error("文件读取失败"));
    reader.readAsDataURL(file);
  });
}

export function ImportPage({ api }: ScreenProps) {
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const [selected, setSelected] = useState<File | null>(null);
  const imports = useLoad((signal) => listImports(api, signal), [api, refresh]);

  if (imports.status === "loading") return <StatusPanel state="loading" />;
  if (imports.status === "error") return <ErrorPanel error={imports.error} />;

  function pick(event: ChangeEvent<HTMLInputElement>) {
    setSelected(event.target.files?.[0] ?? null);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const file = selected;
    if (!file) {
      setError(new Error("请选择资料文件"));
      return;
    }
    const extension = file.name.split(".").pop()?.toLowerCase() ?? "";
    const media_type = mediaTypes[extension];
    if (!media_type) {
      setError(new Error("当前文件格式不在支持范围"));
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const content = ["md", "txt"].includes(extension)
        ? await readText(file)
        : await fileBase64(file);
      const record = await createImport(
        api,
        {
          collection: String(form.get("collection") ?? ""),
          source_type: String(form.get("source_type") ?? "本地文件"),
          source_ref: String(form.get("source_ref") ?? ""),
          source_version: String(form.get("source_version") ?? ""),
          owner_label: String(form.get("owner_label") ?? ""),
          organization_scope: String(form.get("organization_scope") ?? ""),
          license: String(form.get("license") ?? ""),
          region: String(form.get("region") ?? ""),
          file_name: file.name,
          media_type,
          ...(["md", "txt"].includes(extension)
            ? { content }
            : { content_base64: content }),
        },
        newKey("knowledge-import"),
        new AbortController().signal,
      );
      setMessage(`导入记录 ${record.import_id} 已创建，等待核对提取字段`);
      setRefresh((value) => value + 1);
      openScreen("K03", { import: record.import_id });
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  return (
    <K7>
      <PageHead
        title="资料导入"
        actions={<ActionLink href="#K01" label="返回我的知识" />}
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
          <h2>导入知识资料</h2>
          <form onSubmit={submit}>
            <div className="form-grid section-space">
              {[
                ["集合名称", "collection", "运营知识资料"],
                ["来源编号", "source_ref", "DOC-OPS-202611-NEW"],
                ["资料版本", "source_version", "v1.0"],
                ["资料责任人", "owner_label", "周敏"],
                ["组织范围", "organization_scope", "广东运营中心"],
                ["使用许可", "license", "企业内部使用"],
                ["处理区域", "region", "华南一区"],
              ].map(([label, name, value]) => (
                <label key={name} className="field">
                  {label}
                  <input name={name} defaultValue={value} required />
                </label>
              ))}
              <label className="field">
                来源类型
                <select name="source_type" defaultValue="本地文件">
                  <option value="本地文件">本地文件</option>
                  <option value="企业文档连接器">企业文档连接器</option>
                </select>
              </label>
              <label className="upload-zone field full">
                选择资料文件
                <input
                  type="file"
                  id="k2-source-files"
                  accept=".pdf,.docx,.xlsx,.txt,.md"
                  onChange={pick}
                />
                <span className="caption">
                  {selected
                    ? selected.name
                    : "支持 Markdown、TXT、PDF、DOCX、XLSX"}
                </span>
              </label>
            </div>
            <p className="caption">导入后核对资料正文、来源位置和访问范围，再提交审核。</p>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={saving}>
                创建导入记录
              </button>
            </div>
          </form>
        </section>
        <aside>
          <Panel title="后续步骤">
            <ol>
              <li>登记来源与文件信息</li>
              <li>核对提取正文和原文位置</li>
              <li>设置权限并完成审核</li>
              <li>发布后建立检索索引</li>
            </ol>
          </Panel>
          <Panel title="最近导入">
            {imports.data.items.length === 0 ? (
              <p>尚未建立导入记录。</p>
            ) : (
              imports.data.items.slice(0, 5).map((record: ImportView) => (
                <div key={record.import_id} className="studio-row">
                  <span>{record.file_name}</span>
                  <span>{formatMoment(record.created_at)}</span>
                  <ActionLink
                    href={`#K03?import=${encodeURIComponent(record.import_id)}`}
                    label="查看提取"
                    kind="text-button"
                  />
                </div>
              ))
            )}
          </Panel>
        </aside>
      </div>
    </K7>
  );
}

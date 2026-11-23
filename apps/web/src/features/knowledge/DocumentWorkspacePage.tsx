import { useState } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import type { DocumentView } from "./api";
import {
  getDocument,
  getIndex,
  listChunks,
  listDocuments,
  listVersions,
  updateDocument,
} from "./api";
import {
  AccessBand,
  documentStatusLabel,
  formatMoment,
  K7,
  MarkdownBody,
  newKey,
  openScreen,
  useLoad,
} from "./common";
import { screenFor } from "./screens-data";

function headings(body: string): string[] {
  return body
    .split("\n")
    .filter((line) => line.startsWith("#"))
    .map((line) => line.replace(/^#+\s*/, ""))
    .filter(Boolean);
}

function DocumentWorkspace({ api, params, screenId }: ScreenProps & { screenId: "K04" | "K11" }) {
  const screen = screenFor(screenId);
  const [refresh, setRefresh] = useState(0);
  const documentId = params.get("document");
  const documents = useLoad(
    (signal) =>
      Promise.all([
        listDocuments(api, signal, { limit: 100 }),
        documentId ? Promise.resolve(null) : listDocuments(api, signal, { mine: true, limit: 1 }),
      ]),
    [api, documentId, refresh],
  );

  if (documents.status === "loading") return <StatusPanel state="loading" />;
  if (documents.status === "error") return <ErrorPanel error={documents.error} />;
  const [library] = documents.data;
  const resolvedId =
    documentId ?? library.items[0]?.doc_id ?? null;
  if (!resolvedId)
    return (
      <K7>
        <PageHead title={screen.title} />
        <StatusPanel state="empty">
          <p>当前知识空间还没有资料，可从资料导入开始。</p>
        </StatusPanel>
      </K7>
    );

  return (
    <DocumentWorkspaceLoaded
      api={api}
      documentId={resolvedId}
      library={library.items}
      screenId={screenId}
      refresh={() => setRefresh((value) => value + 1)}
    />
  );
}

function DocumentWorkspaceLoaded({
  api,
  documentId,
  library,
  screenId,
  refresh,
}: {
  api: ScreenProps["api"];
  documentId: string;
  library: DocumentView[];
  screenId: "K04" | "K11";
  refresh: () => void;
}) {
  const [search, setSearch] = useState("");
  const [mode, setMode] = useState<"source" | "split" | "reading">("split");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [folder, setFolder] = useState("");
  const [tags, setTags] = useState("");
  const [savedAt, setSavedAt] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const data = useLoad(
    (signal) =>
      Promise.all([
        getDocument(api, documentId, signal),
        listVersions(api, documentId, signal),
        listChunks(api, documentId, signal),
        getIndex(api, documentId, signal),
      ]),
    [api, documentId],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [document, versions, chunks, index] = data.data;
  const editable = document.can_edit;
  const currentTitle = title || document.title;
  const currentBody = body || document.body;
  const currentFolder = folder || document.folder;
  const currentTags = tags || document.tags.join(", ");
  const folders = [...new Set(library.map((item) => item.folder))];
  const filtered = library.filter((item) =>
    [item.title, item.body, item.folder, item.tags.join(" ")]
      .join(" ")
      .toLowerCase()
      .includes(search.toLowerCase()),
  );
  const backlinks = library.filter(
    (item) => item.doc_id !== document.doc_id && item.body.includes(`[[${document.title}]]`),
  );

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const updated = await updateDocument(
        api,
        document.doc_id,
        {
          doc_version: document.doc_version,
          title: currentTitle,
          category: document.category,
          body: currentBody,
          folder: currentFolder,
          tags: currentTags
            .split(/[,，]/)
            .map((item) => item.trim())
            .filter(Boolean),
          source_name: document.source_name,
          source_version: document.source_version,
          source_locator: document.source_locator,
          reason: "保存草稿版本",
        },
        newKey("knowledge-save"),
        new AbortController().signal,
      );
      setTitle(updated.title);
      setBody(updated.body);
      setFolder(updated.folder);
      setTags(updated.tags.join(", "));
      setSavedAt(updated.updated_at);
      refresh();
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  return (
    <K7>
      <PageHead
        title={screenId === "K04" ? "知识正文" : "知识工作空间"}
        actions={
          <>
            <ActionLink href="#K08" label="版本记录" />
            <button
              type="button"
              className="button"
              onClick={() => {
                const url = URL.createObjectURL(new Blob([currentBody], { type: "text/markdown" }));
                const anchor = window.document.createElement("a");
                anchor.href = url;
                anchor.download = `${currentTitle}.md`;
                anchor.click();
                URL.revokeObjectURL(url);
              }}
            >
              导出 Markdown
            </button>
            <button
              type="button"
              className="button primary"
              disabled={!editable || saving}
              onClick={() => void save()}
            >
              保存草稿版本
            </button>
            <ActionLink href={`#K06?document=${encodeURIComponent(document.doc_id)}`} label="审核与发布" />
          </>
        }
      />
      {error ? <ErrorPanel error={error} /> : null}
      {savedAt ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          已保存当前操作记录
        </div>
      ) : null}
      <div className="vault-layout">
        <aside className="vault-files">
          <div className="vault-heading">
            <strong>运营知识空间</strong>
            <button type="button" className="button" onClick={() => openScreen("K17", { new: "1" })}>
              新建
            </button>
          </div>
          <input
            id="vault-search"
            aria-label="搜索知识文件"
            placeholder="搜索文件与内容"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <div className="vault-tree">
            {folders.map((name) => (
              <details key={name} open>
                <summary>
                  <Icon name="book-open" />
                  {name}
                </summary>
                {filtered
                  .filter((item) => item.folder === name)
                  .map((item) => (
                    <button
                      key={item.doc_id}
                      type="button"
                      className={item.doc_id === document.doc_id ? "selected" : ""}
                      onClick={() => openScreen(screenId, { document: item.doc_id })}
                    >
                      <Icon name="file-text" />
                      <span>{item.title}</span>
                    </button>
                  ))}
              </details>
            ))}
          </div>
          <div className="vault-bottom">
            <label className="button">
              导入 Markdown
              <input type="file" accept=".md,.txt" hidden />
            </label>
            <button type="button" className="button">
              关系图谱
            </button>
            <button type="button" className="button">
              回收站
            </button>
          </div>
        </aside>
        <section className="vault-document">
          <div className="vault-tabs">
            <span>
              <Icon name="file-text" />
              {currentTitle}.md
            </span>
            <span id="note-status">
              {editable ? "草稿已自动保存" : "只读 · 企业发布正文"}
            </span>
          </div>
          <div className="vault-tools">
            <div>
              {(["source", "split", "reading"] as const).map((value, position) => (
                <button
                  key={value}
                  type="button"
                  className={`button${mode === value ? " selected" : ""}`}
                  onClick={() => setMode(value)}
                >
                  {["编辑", "分栏", "阅读"][position]}
                </button>
              ))}
            </div>
            <div>
              <button type="button" className="button" disabled={!editable}>
                重命名
              </button>
              <button type="button" className="button" disabled={!editable}>
                移至回收站
              </button>
            </div>
          </div>
          <div className="note-properties">
            <span>资料版本 r{document.doc_version}</span>
            <span>{document.owner_name}</span>
            <span>{documentStatusLabel(document.status)}</span>
            <span>{currentTags}</span>
          </div>
          <div id="knowledge-lifecycle" className="state-strip">
            <Pill value={documentStatusLabel(document.status)} />
            <Pill value={document.published_version ? `已发布 r${document.published_version}` : "尚未发布"} />
            <Pill value={index.state === "Ready" ? `${chunks.items.length} 段已索引` : index.state} />
            <ActionLink
              href={`#K06?document=${encodeURIComponent(document.doc_id)}`}
              label="审核与发布"
              kind="text-button"
            />
            <ActionLink
              href={`#K09?document=${encodeURIComponent(document.doc_id)}`}
              label="分段与索引"
              kind="text-button"
            />
          </div>
          <div className={`note-panes mode-${mode}`}>
            {mode !== "reading" && (
              <textarea
                id="note-editor"
                className="code-editor"
                aria-label="编辑 Markdown 正文"
                value={currentBody}
                readOnly={!editable}
                onChange={(event) => setBody(event.target.value)}
              />
            )}
            {mode !== "source" && <MarkdownBody body={currentBody} />}
          </div>
          <footer className="note-footer">
            <span>{currentBody.length} 字符</span>
            <span>Markdown · UTF-8</span>
            <span>{document.department_label}</span>
          </footer>
        </section>
        <aside className="vault-context">
          <h3>文档目录</h3>
          <div id="note-outline">
            {headings(currentBody).map((heading) => (
              <button key={heading} type="button" className="text-button">
                {heading}
              </button>
            ))}
          </div>
          <h3>反向链接</h3>
          <div id="note-backlinks">
            {backlinks.length === 0 ? (
              <p className="caption">暂无引用此文档的资料</p>
            ) : (
              backlinks.map((item) => (
                <button
                  key={item.doc_id}
                  type="button"
                  className="text-button"
                  onClick={() => openScreen(screenId, { document: item.doc_id })}
                >
                  <Icon name="file-text" />
                  {item.title}
                </button>
              ))
            )}
          </div>
          <h3>资料属性</h3>
          <label className="field">
            文件夹
            <input
              value={currentFolder}
              readOnly={!editable}
              onChange={(event) => setFolder(event.target.value)}
            />
          </label>
          <label className="field">
            标签
            <input
              value={currentTags}
              readOnly={!editable}
              onChange={(event) => setTags(event.target.value)}
            />
          </label>
          <label className="field">
            知识标题
            <input
              value={currentTitle}
              readOnly={!editable}
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <button type="button" className="button" disabled={!editable} onClick={() => void save()}>
            保存属性
          </button>
          <div className="section-space">
            <ActionLink href={`#K09?document=${encodeURIComponent(document.doc_id)}`} label="分段与索引" />
            <ActionLink href={`#K14?document=${encodeURIComponent(document.doc_id)}`} label="处理流水线" />
            <ActionLink href={`#K05?document=${encodeURIComponent(document.doc_id)}`} label="权限与生效" />
            <ActionLink href={`#K08?document=${encodeURIComponent(document.doc_id)}`} label="历史版本与引用" />
            <ActionLink href={`#K07?document=${encodeURIComponent(document.doc_id)}`} label="停用与删除" />
          </div>
          <div className="caption section-space">
            当前 {versions.items.length} 个版本 · 最近更新 {formatMoment(document.updated_at)}
          </div>
        </aside>
      </div>
      <AccessBand
        icon={<Icon name="file-text" />}
        title={`${document.title} · r${document.doc_version}`}
        detail={`${document.source_name} · ${document.source_locator} · ${document.owner_name}`}
        pill={<Pill value={editable ? "可编辑" : "只读"} />}
      />
    </K7>
  );
}

export function KnowledgeDocumentPage(props: ScreenProps) {
  return <DocumentWorkspace {...props} screenId="K04" />;
}

export function KnowledgeEditorPage(props: ScreenProps) {
  return <DocumentWorkspace {...props} screenId="K11" />;
}

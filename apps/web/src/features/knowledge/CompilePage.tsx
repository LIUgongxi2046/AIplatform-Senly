import { useState } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  compileDocument,
  getDocument,
  getIndex,
  listCompilations,
} from "./api";
import type { CompilationView, PipelineFormat } from "./api";
import {
  AccessBand,
  documentStatusLabel,
  formatMoment,
  K7,
  MarkdownBody,
  newKey,
  useLoad,
} from "./common";

const formats: PipelineFormat[] = [
  "Wiki",
  "Graph",
  "Tree",
  "PageIndex",
  "思维导图",
  "时间线",
  "Skills",
];

export function CompilePage({ api, params }: ScreenProps) {
  const documentId = params.get("document");
  const [format, setFormat] = useState<PipelineFormat>("Wiki");
  const [artifact, setArtifact] = useState<CompilationView | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const data = useLoad(
    (signal) => {
      if (!documentId) return Promise.reject(new Error("缺少资料编号"));
      return Promise.all([
        getDocument(api, documentId, signal),
        getIndex(api, documentId, signal),
        listCompilations(api, documentId, signal),
      ]);
    },
    [api, documentId],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [document, index, compilations] = data.data;
  const current = artifact ?? compilations.items[0] ?? null;

  async function compile() {
    if (!documentId) return;
    setSaving(true);
    setError(null);
    try {
      const created = await compileDocument(
        api,
        documentId,
        { doc_version: document.doc_version, format },
        newKey("knowledge-compile"),
        new AbortController().signal,
      );
      setArtifact(created);
      setMessage("已生成保留来源引用的编译产物");
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  function download() {
    if (!current) return;
    const url = URL.createObjectURL(new Blob([current.content], { type: "text/plain" }));
    const anchor = window.document.createElement("a");
    anchor.href = url;
    anchor.download = `${document.title}.${current.format === "Wiki" ? "md" : "txt"}`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  return (
    <K7>
      <PageHead
        title="知识编译产物"
        actions={<ActionLink href="#K04" label="资料详情" />}
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      {error ? <ErrorPanel error={error} /> : null}
      <AccessBand
        icon={<Icon name="layers" />}
        title={`${current?.format ?? format} · ${document.title}`}
        detail={`r${document.doc_version} · 索引 ${index.state} · ${documentStatusLabel(document.status)}`}
        pill={<Pill value={current ? "已生成" : "尚未生成"} />}
      />
      <form
        className="query-bar"
        onSubmit={(event) => {
          event.preventDefault();
          void compile();
        }}
      >
        <label className="field">
          产物格式
          <select
            name="format"
            value={format}
            onChange={(event) => setFormat(event.target.value as PipelineFormat)}
          >
            {formats.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" className="button primary" disabled={saving}>
          编译当前版本
        </button>
        <button type="button" className="button" disabled={!current} onClick={download}>
          导出编译产物
        </button>
      </form>
      <div className="configuration">
        <section>
          {current ? (
            <Panel
              title={`${current.format} · ${document.title}`}
              action={<Pill value={`r${current.doc_version}`} />}
            >
              <p className="caption">
                {current.compilation_id} · 来源 r{current.doc_version} · {formatMoment(current.created_at)}
              </p>
              <MarkdownBody body={current.content} />
            </Panel>
          ) : (
            <Panel title="知识编译产物">
              <p>编译结果保留来源文档、发布版本与片段位置。选择格式后生成当前版本的结构化资料。</p>
            </Panel>
          )}
        </section>
        <aside>
          <Panel title="产物依据">
            <dl className="facts">
              {[
                ["文档编号", document.doc_id],
                ["发布版本", document.published_version ? `r${document.published_version}` : "无"],
                ["来源文件", document.source_name],
                ["来源版本", document.source_version],
                ["索引状态", index.state],
                ["分段数量", index.chunk_count],
              ].map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </Panel>
          <Panel title="生成记录">
            {compilations.items.length === 0 ? (
              <p>尚未生成编译产物。</p>
            ) : (
              compilations.items.slice(0, 6).map((item) => (
                <article key={item.compilation_id} className="studio-row">
                  <span>
                    {item.compilation_id} · {item.format}
                  </span>
                  <span>r{item.doc_version}</span>
                  <Pill value={item.doc_version === document.published_version ? "当前来源" : "历史来源"} />
                </article>
              ))
            )}
          </Panel>
        </aside>
      </div>
    </K7>
  );
}

import { useState } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { getDocument, getIndex, listChunks, rebuildIndex } from "./api";
import {
  AccessBand,
  documentStatusLabel,
  formatMoment,
  K7,
  newKey,
  openScreen,
  useLoad,
} from "./common";

export function SegmentsPage({ api, params }: ScreenProps) {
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
        getIndex(api, documentId, signal),
        listChunks(api, documentId, signal),
      ]);
    },
    [api, documentId, refresh],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [document, index, chunks] = data.data;
  const ready = index.state === "Ready" && chunks.items.length > 0;

  async function rebuild() {
    if (!documentId) return;
    setSaving(true);
    setError(null);
    try {
      await rebuildIndex(
        api,
        documentId,
        { doc_version: document.doc_version },
        newKey("knowledge-index"),
        new AbortController().signal,
      );
      setMessage("当前发布版本的索引已重建");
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
        title="知识分段与索引"
        actions={
          <button
            type="button"
            className="button primary"
            disabled={saving || document.status !== "Published"}
            onClick={() => void rebuild()}
          >
            重建当前版本索引
          </button>
        }
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      {error ? <ErrorPanel error={error} /> : null}
      <AccessBand
        icon={<Icon name="book-open" />}
        title={`${document.title} · r${document.doc_version}`}
        detail={`${document.source_name} · ${documentStatusLabel(document.status)}`}
        pill={<Pill value={index.state === "Ready" ? `${index.chunk_count} 段已索引` : index.state} />}
      />
      <div className="configuration">
        <section>
          {ready ? (
            chunks.items.map((chunk) => (
              <article key={chunk.chunk_id} className="segment-card panel panel-pad">
                <div className="panel-head">
                  <h2>{chunk.section_path.join(" / ") || `第 ${chunk.ordinal + 1} 段`}</h2>
                  <Pill value={`r${chunk.doc_version}`} />
                </div>
                <p>{chunk.text}</p>
                <footer>
                  <span>
                    第 {chunk.locator.line_start}–{chunk.locator.line_end} 行
                  </span>
                  <button type="button" className="text-button">
                    定位原文
                  </button>
                </footer>
                <p className="caption">{chunk.chunk_id}</p>
              </article>
            ))
          ) : (
            <section className="panel panel-pad">
              <h2>{index.state === "Building" ? "正在建立索引" : "尚未建立索引"}</h2>
              <p>
                {document.status === "Published"
                  ? "已发布正文与当前索引尚未对齐。重建索引后显示当前版本分段。"
                  : "草稿内容不会进入检索。请先审核并发布。"}
              </p>
              <ActionLink href="#K06" label="审核与发布" />
            </section>
          )}
        </section>
        <aside>
          <Panel title="索引关联">
            <dl className="facts">
              {[
                ["文档", document.title],
                ["发布版本", document.published_version ? `r${document.published_version}` : "无"],
                ["索引编号", index.manifest_id ?? "未建立"],
                ["索引版本", index.profile_version ?? "未建立"],
                ["分段数量", index.chunk_count],
                ["索引类型", "全文索引"],
                ["向量索引", "待连接模型服务"],
                ["建立时间", formatMoment(index.built_at)],
              ].map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
            <ActionLink
              href={`#K14?document=${encodeURIComponent(document.doc_id)}`}
              label="处理流水线"
            />
          </Panel>
          <Panel title="检索验证">
            <p>片段来源、文档版本与原文行号一同保存。编辑正文后须重新审核发布。</p>
            <button
              type="button"
              className="button primary"
              onClick={() => openScreen("K10", { document: document.doc_id })}
            >
              检索当前文档
            </button>
          </Panel>
        </aside>
      </div>
    </K7>
  );
}

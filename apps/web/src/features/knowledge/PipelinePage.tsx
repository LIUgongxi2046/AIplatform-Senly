import { useState } from "react";
import type { FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { getDocument, getPipeline, savePipeline } from "./api";
import {
  AccessBand,
  K7,
  newKey,
  openScreen,
  useLoad,
} from "./common";

const parsers = [
  "Markdown 标题与文本段",
  "纯文本文本段",
  "外部结构化解析",
  "外部 OCR",
];

export function PipelinePage({ api, params }: ScreenProps) {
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
        getPipeline(api, documentId, signal),
      ]);
    },
    [api, documentId, refresh],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [document, pipeline] = data.data;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!documentId) return;
    const form = new FormData(event.currentTarget);
    setSaving(true);
    setError(null);
    try {
      await savePipeline(
        api,
        documentId,
        {
          doc_version: document.doc_version,
          config: {
            parser: String(form.get("parser") ?? pipeline.config.parser),
            chunk_size: Number(form.get("chunk_size") ?? pipeline.config.chunk_size),
            chunk_overlap: Number(form.get("chunk_overlap") ?? pipeline.config.chunk_overlap),
            embedding_model: String(form.get("embedding_model") ?? pipeline.config.embedding_model),
            rerank_model: String(form.get("rerank_model") ?? pipeline.config.rerank_model),
            metadata_mapping: String(
              form.get("metadata_mapping") ?? pipeline.config.metadata_mapping,
            ),
          },
        },
        newKey("knowledge-pipeline"),
        new AbortController().signal,
      );
      setMessage("流水线新版本已保存，现有索引需重建");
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
        title="知识处理流水线"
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
        icon={<Icon name="workflow" />}
        title={`知识处理流水线 · r${document.doc_version}`}
        detail={`${document.title} · ${document.source_name} · ${document.index_state}`}
        pill={<Pill value={document.index_state === "Ready" ? "索引就绪" : document.index_state} />}
      />
      <div className="configuration">
        <section className="panel panel-pad">
          <h2>知识处理流水线 · r{document.doc_version}</h2>
          <form onSubmit={submit}>
            <div className="form-grid section-space">
              <label className="field">
                解析器
                <select name="parser" defaultValue={pipeline.config.parser}>
                  {parsers.map((parser) => (
                    <option key={parser} value={parser}>
                      {parser}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                分段长度上限
                <input
                  name="chunk_size"
                  type="number"
                  min={200}
                  max={2000}
                  defaultValue={pipeline.config.chunk_size}
                  required
                />
              </label>
              <label className="field">
                重叠长度
                <input
                  name="chunk_overlap"
                  type="number"
                  min={0}
                  max={1999}
                  defaultValue={pipeline.config.chunk_overlap}
                  required
                />
              </label>
              <label className="field">
                Embedding 模型
                <input
                  name="embedding_model"
                  defaultValue={pipeline.config.embedding_model}
                  required
                />
              </label>
              <label className="field">
                重排模型
                <input name="rerank_model" defaultValue={pipeline.config.rerank_model} required />
              </label>
              <label className="field">
                元数据映射
                <input
                  name="metadata_mapping"
                  defaultValue={pipeline.config.metadata_mapping}
                  required
                />
              </label>
            </div>
            <p className="caption">
              Markdown 与纯文本在当前页面完成分段；结构化解析、OCR、向量化和重排通过接入服务执行。
            </p>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={saving}>
                保存流水线新版本
              </button>
              <ActionLink
                href={`#K09?document=${encodeURIComponent(document.doc_id)}`}
                label="重建当前文档索引"
              />
            </div>
          </form>
        </section>
        <aside>
          <Panel title="当前文档处理状态">
            <dl className="facts">
              {[
                ["来源", document.source_name],
                ["已发布版本", document.published_version ? `r${document.published_version}` : "无"],
                ["索引状态", document.index_state],
                ["解析状态", document.parse_state],
                ["向量模型状态", "未连接"],
                ["重排服务状态", "未连接"],
              ].map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </Panel>
          <Panel title="版本关联">
            <p>新流水线配置不会改写历史索引及引用。历史检索保留当时的文档版本和分段方式。</p>
            <button
              type="button"
              className="button"
              onClick={() => openScreen("K09", { document: document.doc_id })}
            >
              查看分段与位置
            </button>
          </Panel>
        </aside>
      </div>
      <div className="section-space">
        <Panel title="处理流水线与质量记录">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">阶段</th>
                  <th scope="col">输入 / 输出</th>
                  <th scope="col">状态</th>
                  <th scope="col">来源</th>
                </tr>
              </thead>
              <tbody>
                {pipeline.stages.map((stage) => (
                  <tr key={stage.stage}>
                    <td>{stage.stage}</td>
                    <td>{stage.input_ref}</td>
                    <td>
                      <Pill value={stage.status} />
                    </td>
                    <td>{stage.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
    </K7>
  );
}

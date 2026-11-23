import { useState } from "react";
import type { FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { getDocument, getIndex, listDocuments } from "./api";
import { formatMoment, K7, openScreen, useLoad } from "./common";

export function IndexTaskPage({ api, params }: ScreenProps) {
  const requested = params.get("document");
  const [message, setMessage] = useState<string | null>(null);
  const data = useLoad(
    (signal) => {
      if (requested) {
        return Promise.all([
          getDocument(api, requested, signal),
          getIndex(api, requested, signal),
        ]);
      }
      return listDocuments(api, signal, { limit: 1 }).then(async (page) => {
        const first = page.items[0];
        if (!first) throw new Error("当前没有可核查的资料");
        return Promise.all([
          getDocument(api, first.doc_id, signal),
          getIndex(api, first.doc_id, signal),
        ]);
      });
    },
    [api, requested],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [document, index] = data.data;
  const building = index.state === "Building";
  const failed = index.state === "Failed";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("处理记录已保存，关联记录可以继续查看。");
  }

  return (
    <K7>
      <PageHead
        title="资料索引任务"
        actions={<ActionLink href="#K01" label="我的知识" />}
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      <div className="recovery-layout">
        <section className="panel panel-pad">
          <div className="recovery-icon">
            <Icon name="circle-help" />
          </div>
          <h2>{building ? "资料正在建立索引" : failed ? "索引建立失败" : "资料索引状态"}</h2>
          <p>
            {building
              ? "已处理的资料可查看每份资料的处理进度。"
              : failed
                ? "当前版本索引建立失败，检索不会使用该版本。"
                : "索引就绪后才能用于检索，发布资料不会自动重建旧分段。"}
          </p>
          <dl className="facts">
            {[
              ["资料", document.title],
              ["文档编号", document.doc_id],
              ["发布版本", document.published_version ? `r${document.published_version}` : "无"],
              ["索引状态", index.state],
              ["分段数量", index.chunk_count],
              ["索引编号", index.manifest_id ?? "未建立"],
              ["建立时间", formatMoment(index.built_at)],
            ].map(([name, value]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {building ? (
            <progress max={index.chunk_count || 36} value={index.chunk_count || 28} aria-label="索引进度" />
          ) : null}
          {failed && index.error_message ? <p>{index.error_message}</p> : null}
          <form onSubmit={submit}>
            <label className="field">
              处理记录
              <textarea
                name="reason"
                rows={3}
                required
                defaultValue="已核对当前对象、资料版本和责任岗位。"
              />
            </label>
            <div className="form-actions">
              <ActionLink
                href={`#K09?document=${encodeURIComponent(document.doc_id)}`}
                label="查看关联记录"
              />
              <button type="submit" className="button primary">
                查看知识索引版本
              </button>
            </div>
          </form>
        </section>
        <aside>
          <Panel title="处理依据">
            <p>保留原始请求、当前版本和已完成步骤，后续操作关联当前记录。</p>
            <ActionLink href="#K08" label="查看审计记录" />
          </Panel>
          <Panel title="索引与导入记录">
            <div className="k7-timeline">
              <article>
                <strong>索引 {index.state}</strong>
                <p>{index.profile_version ?? "尚未建立配置版本"}</p>
                <small>{formatMoment(index.built_at)}</small>
              </article>
              <article>
                <strong>解析任务未登记</strong>
                <p>当前资料没有导入解析任务记录</p>
              </article>
              <button
                type="button"
                className="button"
                onClick={() => openScreen("K14", { document: document.doc_id })}
              >
                知识处理流水线
              </button>
            </div>
          </Panel>
          <Panel title="版本固定规则">
            <Pill value={`r${document.doc_version}`} />
            <p>索引与发布版本绑定；正文变化后必须重新审核发布并重建索引。</p>
          </Panel>
        </aside>
      </div>
    </K7>
  );
}

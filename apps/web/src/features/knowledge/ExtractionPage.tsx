import { useState } from "react";
import type { FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  cancelParse,
  getImport,
  listImports,
  listParseTasks,
  promoteImport,
  reviewExtraction,
  startParse,
} from "./api";
import { formatMoment, K7, newKey, openScreen, useLoad } from "./common";

const stateLabels: Record<string, string> = {
  Pending: "等待提取",
  Running: "正在提取",
  Ready: "提取已核查",
  Failed: "提取失败",
  Cancelled: "已取消",
};

export function ExtractionPage({ api, params }: ScreenProps) {
  const importId = params.get("import");
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const data = useLoad(
    (signal) => {
      if (importId) {
        return Promise.all([
          getImport(api, importId, signal),
          listParseTasks(api, importId, signal),
        ]);
      }
      return listImports(api, signal).then(async (page) => {
        const first = page.items[0];
        if (!first) throw new Error("当前没有可核查的导入记录");
        return Promise.all([
          getImport(api, first.import_id, signal),
          listParseTasks(api, first.import_id, signal),
        ]);
      });
    },
    [api, importId, refresh],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [record, tasks] = data.data;
  const task = tasks.items[0] ?? null;
  const currentFields = task?.fields ?? [];
  const waiting = task?.status === "Pending" || task?.status === "Running";

  async function parse() {
    setSaving(true);
    setError(null);
    try {
      await startParse(
        api,
        record.import_id,
        { parser: "Markdown 标题与文本段" },
        newKey("knowledge-parse"),
        new AbortController().signal,
      );
      setMessage("解析任务已登记");
      setRefresh((value) => value + 1);
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  async function cancel() {
    if (!task) return;
    setSaving(true);
    setError(null);
    try {
      await cancelParse(api, task.task_id, newKey("knowledge-cancel"), new AbortController().signal);
      setMessage("解析任务已取消");
      setRefresh((value) => value + 1);
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  async function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSaving(true);
    setError(null);
    try {
      await reviewExtraction(
        api,
        record.import_id,
        {
          fields: currentFields.map((field, index) => ({
            ...field,
            reviewed_value: String(form.get(`reviewed-${index}`) ?? field.reviewed_value),
            basis: String(form.get(`basis-${index}`) ?? field.basis),
          })),
          confirmed: true,
        },
        newKey("knowledge-extraction"),
        new AbortController().signal,
      );
      setMessage("提取核查已保存，正文仍为待审核草稿");
      setRefresh((value) => value + 1);
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  async function promote() {
    setSaving(true);
    setError(null);
    try {
      const created = await promoteImport(
        api,
        record.import_id,
        { scope: "PERSONAL", folder: "导入资料" },
        newKey("knowledge-promote"),
        new AbortController().signal,
      );
      setMessage("导入资料已转入我的知识");
      openScreen("K04", { document: created.doc_id });
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  return (
    <K7>
      <PageHead
        title="解析与提取"
        actions={<ActionLink href="#K02" label="资料导入" />}
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      {error ? <ErrorPanel error={error} /> : null}
      {waiting ? <StatusPanel state="waiting" /> : null}
      {task?.status === "Cancelled" ? <StatusPanel state="cancelled" /> : null}
      <div className="review-layout">
        <section>
          <Panel title="导入源文件">
            <dl className="facts">
              {[
                ["导入编号", record.import_id],
                ["文件", record.file_name],
                ["来源编号", record.source_ref],
                ["来源类型", record.source_type],
                ["来源版本", record.source_version],
                ["提取方式", task?.parser ?? "尚未开始"],
                ["处理状态", stateLabels[task?.status ?? "Pending"] ?? "等待提取"],
                ["更新时间", formatMoment(record.updated_at)],
              ].map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </Panel>
          <Panel
            title="原始内容"
            action={<Pill value={record.media_type} />}
          >
            <pre className="code-preview">{record.content || "当前格式尚未连接解析服务。"}</pre>
          </Panel>
        </section>
        <section>
          <Panel
            title="提取与核查"
            action={
              <button type="button" className="button" disabled={saving} onClick={() => void parse()}>
                开始解析
              </button>
            }
          >
            {task?.status === "Failed" ? (
              <div className="k7-empty">
                <strong>提取失败</strong>
                <p>{task.error_message}</p>
              </div>
            ) : null}
            <form onSubmit={review}>
              <div className="form-grid section-space">
                {currentFields.length === 0 ? (
                  <p>当前没有可核查字段，先运行解析。</p>
                ) : (
                  currentFields.map((field, index) => (
                    <div
                      key={`${task?.task_id}:${index}:${field.original_locator}`}
                      className="field full"
                    >
                      <strong>{field.field}</strong>
                      <small className="caption">{field.original_locator}</small>
                      <label className="field">
                        提取值
                        <input value={field.extracted_value} readOnly />
                      </label>
                      <label className="field">
                        审核值
                        <input
                          name={`reviewed-${index}`}
                          defaultValue={field.reviewed_value}
                          required
                        />
                      </label>
                      <label className="field">
                        核查依据
                        <input name={`basis-${index}`} defaultValue={field.basis} required />
                      </label>
                    </div>
                  ))
                )}
                <label className="field">
                  当前核查人
                  <input value="李晓晴" readOnly />
                </label>
              </div>
              <label className="review-checks">
                <input type="checkbox" required /> 已核对当前文件、提取正文及来源位置
              </label>
              <div className="form-actions">
                <button type="submit" className="button primary" disabled={saving}>
                  保存核查
                </button>
                <button
                  type="button"
                  className="button"
                  disabled={saving || !task || !waiting}
                  onClick={() => void cancel()}
                >
                  取消任务
                </button>
                <button
                  type="button"
                  className="button"
                  disabled={saving || record.status !== "Ready"}
                  onClick={() => void promote()}
                >
                  导入资料
                </button>
                <ActionLink href="#K02" label="返回导入" />
              </div>
            </form>
          </Panel>
        </section>
      </div>
    </K7>
  );
}

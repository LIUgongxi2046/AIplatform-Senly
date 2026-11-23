import { useState } from "react";
import type { FormEvent } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { listConflicts, resolveConflict } from "./api";
import { formatMoment, K7, newKey, openScreen, useLoad } from "./common";

export function ConflictPage({ api, params }: ScreenProps) {
  const requested = params.get("conflict");
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const data = useLoad((signal) => listConflicts(api, signal), [api, refresh]);

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const conflict =
    data.data.items.find((item) => item.conflict_id === requested) ??
    data.data.items.find((item) => item.status === "Open") ??
    data.data.items[0];
  if (!conflict)
    return (
      <K7>
        <PageHead title="版本冲突处理" actions={<ActionLink href="#K01" label="我的知识" />} />
        <StatusPanel state="empty">
          <p>当前没有版本冲突记录。</p>
        </StatusPanel>
      </K7>
    );

  const conflictId = conflict.conflict_id;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSaving(true);
    setError(null);
    try {
      await resolveConflict(
        api,
        conflictId,
        { resolution: "DraftKept", reason: String(form.get("reason") ?? "").trim() },
        newKey("knowledge-conflict"),
        new AbortController().signal,
      );
      setMessage("已保留草稿版本，回到编辑后可继续核对合并");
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
        title="版本冲突处理"
        actions={<ActionLink href="#K01" label="我的知识" />}
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      {error ? <ErrorPanel error={error} /> : null}
      <div className="recovery-layout">
        <section className="panel panel-pad">
          <div className="recovery-icon">
            <Icon name="circle-help" />
          </div>
          <h2>资料存在更新版本</h2>
          <p>保留本地草稿和已发布版本，先核对冲突，再在编辑器完成合并。</p>
          <dl className="facts">
            {[
              ["冲突编号", conflict.conflict_id],
              ["文档", conflict.doc_id],
              ["本地版本", `r${conflict.base_version}`],
              ["当前版本", `r${conflict.published_version}`],
              ["状态", conflict.status],
              ["记录时间", formatMoment(conflict.created_at)],
            ].map(([name, value]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {conflict.status === "Open" ? (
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
                  href={`#K11?document=${encodeURIComponent(conflict.doc_id)}`}
                  label="查看关联记录"
                />
                <button type="submit" className="button primary" disabled={saving}>
                  保留草稿并回到编辑
                </button>
              </div>
            </form>
          ) : (
            <div className="form-actions">
              <Pill value={conflict.status} />
              <ActionLink
                href={`#K11?document=${encodeURIComponent(conflict.doc_id)}`}
                label="保留草稿并回到编辑"
                kind="button primary"
              />
            </div>
          )}
        </section>
        <aside>
          <Panel title="处理依据">
            <p>保留原始请求、当前版本和已完成步骤，后续操作关联当前记录。</p>
            <ActionLink href="#K08" label="查看审计记录" />
            <button
              type="button"
              className="button"
              onClick={() => openScreen("K08", { document: conflict.doc_id })}
            >
              历史版本与引用
            </button>
          </Panel>
          <Panel title="版本固定规则">
            <dl className="facts">
              <div>
                <dt>本地草稿</dt>
                <dd>r{conflict.base_version}</dd>
              </div>
              <div>
                <dt>发布版本</dt>
                <dd>r{conflict.published_version}</dd>
              </div>
              <div>
                <dt>合并依据</dt>
                <dd>人工核对</dd>
              </div>
            </dl>
          </Panel>
        </aside>
      </div>
    </K7>
  );
}

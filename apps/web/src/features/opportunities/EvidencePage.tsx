import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  EmptyState,
  Facts,
  Pagination,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { Dialog } from "../../components/Dialog";
import { resourceKey } from "../../app/context";
import type { EvidenceInput, EvidenceState, EvidenceView } from "./api";
import { createEvidence, idempotencyKey, listEvidence, listScenes } from "./api";
import { SceneSelect, formatDateTime } from "./support";

const EVIDENCE_STATES: EvidenceState[] = ["Pending", "Verified", "Stale"];

export function EvidencePage({ context, api, params, workbench }: ScreenProps) {
  const navigate = useNavigate();
  const scene_id = params.get("scene");
  const [search, setSearch] = useState("");
  const [applied, setApplied] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(12);
  const [selected, setSelected] = useState<EvidenceView | null>(null);
  const [registering, setRegistering] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const scenes = useQuery({
    queryKey: resourceKey(context, "opportunity-scenes", { limit: 100 }),
    queryFn: ({ signal }) => listScenes(api, { limit: 100 }, signal),
  });
  const evidence = useQuery({
    queryKey: resourceKey(context, "opportunity-evidence", {
      scene_id,
      applied,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listEvidence(
        api,
        {
          scene_id: scene_id ?? undefined,
          query: applied || undefined,
          cursor: page === 1 ? undefined : String((page - 1) * pageSize),
          limit: pageSize,
        },
        signal,
      ),
  });
  if (scenes.isPending || evidence.isPending)
    return <StatusPanel state="loading" />;
  if (scenes.isError) return <ErrorPanel error={scenes.error} />;
  if (evidence.isError) return <ErrorPanel error={evidence.error} />;
  if (!scenes.data || !evidence.data) return <StatusPanel state="empty" />;
  const manage = workbench === "governance";
  const clear = () => {
    setSearch("");
    setApplied("");
    setPage(1);
    navigate("/B04");
  };
  return (
    <section aria-label="场景证据">
      <div className="page-actions">
        {manage ? (
          <button
            type="button"
            className="button primary"
            onClick={() => {
              setError(null);
              setRegistering(true);
            }}
          >
            登记证据
          </button>
        ) : (
          <StatusPanel state="waiting">
            <p>当前岗位只能查看证据，不能登记新证据</p>
          </StatusPanel>
        )}
      </div>
      <SceneSelect
        scenes={scenes.data.items}
        current={scene_id}
        label="选择场景"
        onChange={(value) =>
          navigate(
            value === ""
              ? "/B04"
              : `/B04?scene=${encodeURIComponent(value)}`,
          )
        }
      />
      <Panel title="来源、核查状态与关联场景">
        <form
          className="work7-filters"
          onSubmit={(event) => {
            event.preventDefault();
            setApplied(search.trim());
            setPage(1);
          }}
        >
          <label className="search-field">
            <input
              type="search"
              value={search}
              aria-label="搜索当前场景记录"
              placeholder="搜索当前场景记录"
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <button type="submit" className="button">
            查询
          </button>
          <button type="button" className="button" onClick={clear}>
            重置
          </button>
          <span>{evidence.data.total} 条记录</span>
        </form>
        {evidence.data.items.length === 0 ? (
          <EmptyState title="没有找到相关记录" onClear={clear} />
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">证据</th>
                    <th scope="col">来源与版本</th>
                    <th scope="col">关联场景</th>
                    <th scope="col">核查日期</th>
                    <th scope="col">状态</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {evidence.data.items.map((item) => (
                    <tr key={item.evidence_id}>
                      <td>
                        <button
                          type="button"
                          className="table-record"
                          onClick={() => setSelected(item)}
                        >
                          {item.title}
                        </button>
                      </td>
                      <td>
                        {item.source}
                        <small>{item.version_label}</small>
                      </td>
                      <td>
                        {scenes.data.items.find(
                          (scene) => scene.scene_id === item.scene_id,
                        )?.title ?? "尚未关联建设场景"}
                      </td>
                      <td>{item.checked_on ?? "未核查"}</td>
                      <td>
                        <Pill value={item.state_label} />
                      </td>
                      <td>
                        <button
                          type="button"
                          className="text-button"
                          onClick={() => setSelected(item)}
                        >
                          查看来源
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              total={evidence.data.total}
              page={page}
              pageSize={pageSize}
              onPageChange={setPage}
              onPageSizeChange={(size) => {
                setPageSize(size);
                setPage(1);
              }}
            />
          </>
        )}
      </Panel>
      {selected !== null ? (
        <Dialog title={`证据来源 · ${selected.title}`} close={() => setSelected(null)}>
          <Facts
            fields={{
              证据编号: selected.evidence_id,
              建设场景:
                scenes.data.items.find(
                  (scene) => scene.scene_id === selected.scene_id,
                )?.title ?? "尚未关联",
              来源: selected.source,
              版本: selected.version_label,
              发布日期: selected.published_on ?? "未登记",
              核查日期: selected.checked_on ?? "未核查",
              原文位置: selected.locator,
              业务环节: selected.business_step,
              状态: selected.state_label,
              行业事实: selected.industry_fact,
              证据局限: selected.limits,
              登记来源: formatDateTime(selected.created_at),
            }}
          />
          <p>{selected.note}</p>
        </Dialog>
      ) : null}
      {registering ? (
        <Dialog title="登记场景证据" close={() => setRegistering(false)}>
          <form
            data-scene7-form="evidence"
            onSubmit={(event) => {
              event.preventDefault();
              const data = new FormData(event.currentTarget);
              const targetScene = String(data.get("sceneId") ?? "");
              if (targetScene === "") {
                setError(new Error("请选择建设场景"));
                return;
              }
              const body: EvidenceInput = {
                scene_id: targetScene,
                title: String(data.get("title") ?? "").trim(),
                source: String(data.get("source") ?? "").trim(),
                version_label: String(data.get("version") ?? "").trim(),
                locator: String(data.get("locator") ?? "").trim(),
                published_on: String(data.get("published") ?? "") || null,
                checked_on: String(data.get("checked") ?? "") || null,
                state: String(data.get("state") ?? "Pending") as EvidenceState,
                industry_fact: String(data.get("fact") ?? "").trim(),
                limits: String(data.get("limits") ?? "").trim(),
                business_step: String(data.get("step") ?? "").trim(),
                note: String(data.get("note") ?? "").trim(),
              };
              if (
                body.title === "" ||
                body.source === "" ||
                body.version_label === "" ||
                body.locator === "" ||
                body.industry_fact === "" ||
                body.limits === "" ||
                body.business_step === "" ||
                body.note === ""
              ) {
                setError(new Error("请完整填写证据名称、来源、版本、位置与核查依据"));
                return;
              }
              if (body.state === "Verified" && !body.checked_on) {
                setError(new Error("已核查证据需要核查日期"));
                return;
              }
              setPending(true);
              void createEvidence(
                api,
                targetScene,
                body,
                idempotencyKey("create-evidence"),
                new AbortController().signal,
              ).then(
                () => {
                  setPending(false);
                  setRegistering(false);
                  void evidence.refetch();
                },
                (reason: unknown) => {
                  setPending(false);
                  setError(reason);
                },
              );
            }}
          >
            <div className="form-grid">
              <label className="field">
                建设场景
                <select name="sceneId" defaultValue={scene_id ?? ""} required>
                  <option value="">请选择建设场景</option>
                  {scenes.data.items.map((scene) => (
                    <option key={scene.scene_id} value={scene.scene_id}>
                      {scene.title}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                证据名称
                <input name="title" required />
              </label>
              <label className="field">
                来源
                <input name="source" required />
              </label>
              <label className="field">
                资料版本
                <input name="version" required />
              </label>
              <label className="field">
                原文位置或业务编号
                <input name="locator" required />
              </label>
              <label className="field">
                发布日期
                <input type="date" name="published" />
              </label>
              <label className="field">
                核查日期
                <input type="date" name="checked" />
              </label>
              <label className="field">
                核查状态
                <select name="state" defaultValue="Pending">
                  {EVIDENCE_STATES.map((state) => (
                    <option key={state}>{state}</option>
                  ))}
                </select>
              </label>
              <label className="field full">
                行业事实
                <textarea name="fact" rows={3} required />
              </label>
              <label className="field full">
                证据局限
                <textarea name="limits" rows={3} required />
              </label>
              <label className="field">
                适用业务环节
                <input name="step" required />
              </label>
              <label className="field full">
                核查依据与局限说明
                <textarea name="note" rows={3} required />
              </label>
            </div>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={pending}>
                保存证据记录
              </button>
            </div>
            {pending ? (
              <StatusPanel state="waiting">
                <p>正在保存证据</p>
              </StatusPanel>
            ) : null}
            {error !== null ? <ErrorPanel error={error} /> : null}
          </form>
        </Dialog>
      ) : null}
    </section>
  );
}

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  Facts,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import {
  createRoadmap,
  getScene,
  idempotencyKey,
  listRoadmaps,
  listScenes,
  type RoadmapInput,
} from "./api";
import { SceneSelect, splitRefs, formatDateTime } from "./support";

interface PlanForm {
  near: string;
  long: string;
  priority: string;
  dependencies: string;
  resources: string;
  acceptance: string;
  receiver: string;
  decision: string;
  evidence: string;
  reason: string;
}

const EMPTY: PlanForm = {
  near: "",
  long: "",
  priority: "P0",
  dependencies: "",
  resources: "",
  acceptance: "",
  receiver: "",
  decision: "ROADMAP-v1.0",
  evidence: "",
  reason: "",
};

export function RoadmapPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const scene_id = params.get("scene");
  const [form, setForm] = useState<PlanForm>(EMPTY);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const scenes = useQuery({
    queryKey: resourceKey(context, "opportunity-scenes", { limit: 100 }),
    queryFn: ({ signal }) => listScenes(api, { limit: 100 }, signal),
  });
  const scene = useQuery({
    queryKey: resourceKey(context, "opportunity-scene", { scene_id }),
    queryFn: ({ signal }) => getScene(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  const roadmaps = useQuery({
    queryKey: resourceKey(context, "opportunity-roadmaps", { scene_id }),
    queryFn: ({ signal }) => listRoadmaps(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  if (
    scenes.isPending ||
    (scene_id !== null && (scene.isPending || roadmaps.isPending))
  )
    return <StatusPanel state="loading" />;
  const failed = [scenes, scene, roadmaps].find((query) => query.isError);
  if (failed?.isError) return <ErrorPanel error={failed.error} />;
  if (!scenes.data) return <StatusPanel state="empty" />;
  const update = (name: keyof PlanForm, value: string) => {
    setForm((existing) => ({ ...existing, [name]: value }));
    setSaved(null);
  };
  const submit = () => {
    if (!scene.data) return;
    setError(null);
    setSaved(null);
    const body: RoadmapInput = {
      near_term_goal: form.near.trim(),
      long_term_goal: form.long.trim(),
      priority: form.priority,
      dependencies: splitRefs(form.dependencies),
      resources: splitRefs(form.resources),
      acceptance_conditions: form.acceptance.trim(),
      receiver_id: form.receiver.trim(),
      decision_version: form.decision.trim(),
      evidence_refs: splitRefs(form.evidence),
      reason: form.reason.trim(),
    };
    if (
      body.near_term_goal === "" ||
      body.long_term_goal === "" ||
      body.dependencies.length === 0 ||
      body.resources.length === 0 ||
      body.acceptance_conditions === "" ||
      body.receiver_id === "" ||
      body.decision_version === "" ||
      body.evidence_refs.length === 0 ||
      body.reason === ""
    ) {
      setError(new Error("请完整填写目标、依赖、资源、验收条件、接收人、版本与依据"));
      return;
    }
    setPending(true);
    void createRoadmap(
      api,
      scene.data.scene_id,
      body,
      scene.data.version,
      idempotencyKey("create-roadmap"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(`r${view.revision}`);
        setForm((existing) => ({ ...existing, reason: "" }));
        void scene.refetch();
        void roadmaps.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  return (
    <section aria-label="建设计划">
      {scene_id !== null ? (
        <SceneSelect
          scenes={scenes.data.items}
          current={scene_id}
          onChange={(value) =>
            navigate(
              value === ""
                ? "/B06"
                : `/B06?scene=${encodeURIComponent(value)}`,
            )
          }
        />
      ) : null}
      <Panel title="阶段与下一步核查">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">建设场景</th>
                <th scope="col">原状态 / 版本</th>
                <th scope="col">依赖与范围</th>
                <th scope="col">核查事项</th>
                <th scope="col">责任人</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {scenes.data.items.map((item) => (
                <tr key={item.scene_id}>
                  <td>
                    <Link
                      className="table-record"
                      to={`/B06?scene=${encodeURIComponent(item.scene_id)}`}
                    >
                      {item.title}
                    </Link>
                  </td>
                  <td>
                    <Pill value={item.status_label} />
                    <small>{item.published_version}</small>
                  </td>
                  <td>
                    {item.dependencies.join("；")}
                    <small>{item.scope}</small>
                  </td>
                  <td>{item.criteria.map((criterion) => criterion.pending).join("；")}</td>
                  <td>{item.owner_name}</td>
                  <td>
                    <Link
                      className="text-button"
                      to={`/B06?scene=${encodeURIComponent(item.scene_id)}`}
                    >
                      查看计划
                    </Link>
                    <Link className="text-button" to="/B09">
                      就绪评审
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      {scene_id !== null && scene.data ? (
        <>
          <div className="section-space grid-two">
            <Panel title="建设场景">
              <Facts
                fields={{
                  场景: scene.data.title,
                  业务域: scene.data.domain,
                  业务入口: scene.data.system,
                  责任人: scene.data.owner_name,
                  批准范围: scene.data.scope,
                  业务目标: scene.data.objective,
                  当前状态: scene.data.status_label,
                  准入状态: scene.data.readiness_label,
                }}
              />
            </Panel>
            <Panel title="计划记录">
              {roadmaps.data && roadmaps.data.items.length > 0 ? (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">版本</th>
                        <th scope="col">优先级</th>
                        <th scope="col">接收人</th>
                        <th scope="col">登记时间</th>
                      </tr>
                    </thead>
                    <tbody>
                      {roadmaps.data.items.map((item) => (
                        <tr key={item.roadmap_id}>
                          <td>r{item.revision}</td>
                          <td>{item.priority}</td>
                          <td>{item.receiver_name}</td>
                          <td>{formatDateTime(item.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p>当前场景尚未登记建设计划。</p>
              )}
            </Panel>
          </div>
          <div className="section-space">
            <Panel title="登记建设计划">
              {!scene.data.can_manage ? (
                <StatusPanel state="waiting">
                  <p>当前岗位只读，不能登记建设计划</p>
                </StatusPanel>
              ) : (
                <form
                  onSubmit={(event) => {
                    event.preventDefault();
                    submit();
                  }}
                >
                  <div className="form-grid">
                    <label className="field">
                      近期目标
                      <textarea
                        rows={2}
                        value={form.near}
                        onChange={(event) => update("near", event.target.value)}
                        required
                      />
                    </label>
                    <label className="field">
                      长期目标
                      <textarea
                        rows={2}
                        value={form.long}
                        onChange={(event) => update("long", event.target.value)}
                        required
                      />
                    </label>
                    <label className="field">
                      业务优先级
                      <input
                        value={form.priority}
                        onChange={(event) => update("priority", event.target.value)}
                        required
                      />
                    </label>
                    <label className="field">
                      依赖
                      <input
                        value={form.dependencies}
                        onChange={(event) =>
                          update("dependencies", event.target.value)
                        }
                        placeholder="销售指标 v1.6；门店对象 v2.1"
                        required
                      />
                    </label>
                    <label className="field">
                      资源
                      <input
                        value={form.resources}
                        onChange={(event) => update("resources", event.target.value)}
                        placeholder="运营 2 人；开发 2 人"
                        required
                      />
                    </label>
                    <label className="field">
                      验收条件
                      <input
                        value={form.acceptance}
                        onChange={(event) =>
                          update("acceptance", event.target.value)
                        }
                        required
                      />
                    </label>
                    <label className="field">
                      接收人编号
                      <input
                        value={form.receiver}
                        onChange={(event) => update("receiver", event.target.value)}
                        placeholder="接收人 principal UUID"
                        required
                      />
                    </label>
                    <label className="field">
                      决定版本
                      <input
                        value={form.decision}
                        onChange={(event) => update("decision", event.target.value)}
                        required
                      />
                    </label>
                    <label className="field">
                      证据编号或资料位置
                      <input
                        value={form.evidence}
                        onChange={(event) => update("evidence", event.target.value)}
                        required
                      />
                    </label>
                  </div>
                  <label className="field">
                    处理依据与后续事项
                    <textarea
                      rows={3}
                      value={form.reason}
                      onChange={(event) => update("reason", event.target.value)}
                      required
                    />
                  </label>
                  <div className="form-actions">
                    <button type="submit" className="button primary" disabled={pending}>
                      保存建设计划
                    </button>
                    <Link className="button" to="/B03">
                      返回场景
                    </Link>
                  </div>
                  {pending ? (
                    <StatusPanel state="waiting">
                      <p>正在保存建设计划</p>
                    </StatusPanel>
                  ) : null}
                  {saved !== null ? (
                    <StatusPanel state="waiting">
                      <p>建设计划已保存：{saved}</p>
                    </StatusPanel>
                  ) : null}
                  {error !== null ? <ErrorPanel error={error} /> : null}
                </form>
              )}
            </Panel>
          </div>
        </>
      ) : null}
    </section>
  );
}

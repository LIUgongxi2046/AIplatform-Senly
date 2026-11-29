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
  createScore,
  getScene,
  idempotencyKey,
  listScenes,
  listScores,
  sceneHistory,
  type ScoreInput,
} from "./api";
import { SceneSelect, formatDateTime } from "./support";

interface ScoreForm {
  value: string;
  data: string;
  frequency: string;
  delivery: string;
  evidence: string;
  reason: string;
  verified: boolean;
}

const EMPTY: ScoreForm = {
  value: "",
  data: "",
  frequency: "",
  delivery: "",
  evidence: "EVI-REPORT-v1.2",
  reason: "",
  verified: false,
};

function parsePoints(value: string, maximum: number): number | null {
  if (value.trim() === "") return null;
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 0 || parsed > maximum) return null;
  return parsed;
}

export function ScorePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const scene_id = params.get("scene");
  const [form, setForm] = useState<ScoreForm>(EMPTY);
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
  const scores = useQuery({
    queryKey: resourceKey(context, "opportunity-scores", { scene_id }),
    queryFn: ({ signal }) => listScores(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  const history = useQuery({
    queryKey: resourceKey(context, "opportunity-history", { scene_id }),
    queryFn: ({ signal }) => sceneHistory(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  if (
    scenes.isPending ||
    (scene_id !== null &&
      (scene.isLoading || scores.isLoading || history.isLoading))
  )
    return <StatusPanel state="loading" />;
  const failed = [scenes, scene, scores, history].find((query) => query.isError);
  if (failed?.isError) return <ErrorPanel error={failed.error} />;
  if (!scenes.data) return <StatusPanel state="empty" />;
  if (scene_id === null) {
    return (
      <section aria-label="场景评分">
        <Panel title="选择要核查的场景">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">场景</th>
                  <th scope="col">责任人</th>
                  <th scope="col">当前状态</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {scenes.data.items.map((item) => (
                  <tr key={item.scene_id}>
                    <td>{item.title}</td>
                    <td>{item.owner_name}</td>
                    <td>
                      <Pill value={item.status_label} />
                    </td>
                    <td>
                      <Link
                        className="text-button"
                        to={`/B05?scene=${encodeURIComponent(item.scene_id)}`}
                      >
                        登记场景评分
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </section>
    );
  }
  if (!scene.data || !scores.data || !history.data)
    return <StatusPanel state="loading" />;
  const current = scene.data;
  const update = (name: keyof ScoreForm, value: string | boolean) => {
    setForm((existing) => ({ ...existing, [name]: value }));
    setSaved(null);
  };
  const submit = () => {
    setError(null);
    setSaved(null);
    const points = {
      value: parsePoints(form.value, 30),
      data: parsePoints(form.data, 30),
      frequency: parsePoints(form.frequency, 20),
      delivery: parsePoints(form.delivery, 20),
    };
    if (
      points.value === null ||
      points.data === null ||
      points.frequency === null ||
      points.delivery === null
    ) {
      setError(new Error("请填写 0–30、0–30、0–20、0–20 范围内的整数评分"));
      return;
    }
    if (form.evidence.trim() === "" || form.reason.trim() === "") {
      setError(new Error("请填写证据编号或资料位置，以及处理依据"));
      return;
    }
    if (!form.verified) {
      setError(new Error("请先核对当前对象、范围、材料版本与本次结论"));
      return;
    }
    const body: ScoreInput = {
      value_points: points.value,
      data_points: points.data,
      frequency_points: points.frequency,
      delivery_points: points.delivery,
      evidence_refs: form.evidence
        .split(/[,\n，；;]/)
        .map((item) => item.trim())
        .filter((item) => item.length > 0),
      reason: form.reason.trim(),
      verified: true,
    };
    if (body.evidence_refs.length === 0) {
      setError(new Error("请至少填写一个证据编号或资料位置"));
      return;
    }
    setPending(true);
    void createScore(
      api,
      current.scene_id,
      body,
      current.version,
      idempotencyKey("create-score"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.weighted_score ?? "Unknown");
        setForm((existing) => ({ ...existing, reason: "", verified: false }));
        void scene.refetch();
        void scores.refetch();
        void history.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  return (
    <section aria-label="场景评分">
      <SceneSelect
        scenes={scenes.data.items}
        current={scene_id}
        onChange={(value) =>
          navigate(
            value === ""
              ? "/B05"
              : `/B05?scene=${encodeURIComponent(value)}`,
          )
        }
      />
      <div className="grid-two">
        <Panel title="原场景范围">
          <Facts
            fields={{
              业务目标: current.objective,
              批准范围: current.scope,
              当前发布版本: current.published_version,
              原就绪评分:
                current.latest_score === null
                  ? "未评分"
                  : `${current.latest_score} / 100`,
              原预算:
                current.budget === null ? "未登记" : `¥${current.budget}`,
              证据引用: current.evidence_refs.join("、"),
              准入状态: current.readiness_label,
            }}
          />
        </Panel>
        <Panel title="已登记评分">
          {scores.data.items.length === 0 ? (
            <p>当前场景尚无评分记录。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">版本</th>
                    <th scope="col">加权结果</th>
                    <th scope="col">状态</th>
                    <th scope="col">登记时间</th>
                  </tr>
                </thead>
                <tbody>
                  {scores.data.items.map((score) => (
                    <tr key={score.score_id}>
                      <td>r{score.revision}</td>
                      <td>{score.weighted_score ?? "Unknown"}</td>
                      <td>
                        <Pill value={score.score_state} />
                      </td>
                      <td>{formatDateTime(score.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="登记场景评分">
          {!current.can_manage ? (
            <StatusPanel state="waiting">
              <p>当前岗位不能登记场景评分</p>
            </StatusPanel>
          ) : (
            <form
              data-scene7-form="review"
              data-page="B05"
              onSubmit={(event) => {
                event.preventDefault();
                submit();
              }}
            >
              <div className="form-grid">
                <label className="field">
                  业务价值（0–30）
                  <input
                    type="number"
                    min={0}
                    max={30}
                    step={1}
                    value={form.value}
                    onChange={(event) => update("value", event.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  数据条件（0–30）
                  <input
                    type="number"
                    min={0}
                    max={30}
                    step={1}
                    value={form.data}
                    onChange={(event) => update("data", event.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  使用频率（0–20）
                  <input
                    type="number"
                    min={0}
                    max={20}
                    step={1}
                    value={form.frequency}
                    onChange={(event) =>
                      update("frequency", event.target.value)
                    }
                    required
                  />
                </label>
                <label className="field">
                  交付条件（0–20）
                  <input
                    type="number"
                    min={0}
                    max={20}
                    step={1}
                    value={form.delivery}
                    onChange={(event) => update("delivery", event.target.value)}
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
              <label className="review-checks">
                <input
                  type="checkbox"
                  checked={form.verified}
                  onChange={(event) => update("verified", event.target.checked)}
                  required
                />
                已核对当前对象、范围、材料版本与本次结论
              </label>
              <div className="form-actions">
                <button type="submit" className="button primary" disabled={pending}>
                  保存核查记录
                </button>
                <Link className="button" to={`/B03?scene=${encodeURIComponent(current.scene_id)}`}>
                  返回场景
                </Link>
              </div>
              {pending ? (
                <StatusPanel state="waiting">
                  <p>正在保存评分</p>
                </StatusPanel>
              ) : null}
              {saved !== null ? (
                <StatusPanel state="waiting">
                  <p>评分记录已保存：{saved}</p>
                </StatusPanel>
              ) : null}
              {error !== null ? <ErrorPanel error={error} /> : null}
            </form>
          )}
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="建设处理记录">
          {history.data.items.length === 0 ? (
            <p>当前对象尚无新增处理记录。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">记录 / 时间</th>
                    <th scope="col">类型</th>
                    <th scope="col">处理内容</th>
                  </tr>
                </thead>
                <tbody>
                  {history.data.items.map((item) => (
                    <tr key={`${item.kind}-${item.object_id}`}>
                      <td>
                        {item.object_id.slice(0, 8)}
                        <small>{formatDateTime(item.at)}</small>
                      </td>
                      <td>{item.kind}</td>
                      <td>{item.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </section>
  );
}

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
  getScene,
  listExits,
  listReviews,
  listRoadmaps,
  listScenes,
  listScores,
  sceneHistory,
} from "./api";
import { SceneSelect, formatDateTime } from "./support";

export function SceneDetailPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const scene_id = params.get("scene");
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
  const roadmaps = useQuery({
    queryKey: resourceKey(context, "opportunity-roadmaps", { scene_id }),
    queryFn: ({ signal }) => listRoadmaps(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  const reviews = useQuery({
    queryKey: resourceKey(context, "opportunity-reviews", { scene_id }),
    queryFn: ({ signal }) => listReviews(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  const exits = useQuery({
    queryKey: resourceKey(context, "opportunity-exits", { scene_id }),
    queryFn: ({ signal }) => listExits(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  const history = useQuery({
    queryKey: resourceKey(context, "opportunity-history", { scene_id }),
    queryFn: ({ signal }) => sceneHistory(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  if (scenes.isPending) return <StatusPanel state="loading" />;
  if (scenes.isError) return <ErrorPanel error={scenes.error} />;
  if (!scenes.data) return <StatusPanel state="empty" />;
  if (scene_id === null) {
    return (
      <section aria-label="场景目录">
        <Panel title="选择建设场景">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">场景</th>
                  <th scope="col">责任人</th>
                  <th scope="col">发布版本</th>
                  <th scope="col">当前状态</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {scenes.data.items.map((item) => (
                  <tr key={item.scene_id}>
                    <td>
                      <Link
                        className="table-record"
                        to={`/B03?scene=${encodeURIComponent(item.scene_id)}`}
                      >
                        {item.title}
                      </Link>
                    </td>
                    <td>{item.owner_name}</td>
                    <td>{item.published_version}</td>
                    <td>
                      <Pill value={item.status_label} />
                    </td>
                    <td>
                      <Link
                        className="text-button"
                        to={`/B03?scene=${encodeURIComponent(item.scene_id)}`}
                      >
                        打开场景详情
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
  const pending = [scene, scores, roadmaps, reviews, exits, history].some(
    (query) => query.isPending,
  );
  const failed = [scene, scores, roadmaps, reviews, exits, history].find(
    (query) => query.isError,
  );
  if (pending) return <StatusPanel state="loading" />;
  if (failed?.isError) return <ErrorPanel error={failed.error} />;
  if (
    !scene.data ||
    !scores.data ||
    !roadmaps.data ||
    !reviews.data ||
    !exits.data ||
    !history.data
  )
    return <StatusPanel state="loading" />;
  const current = scene.data;
  const pendingCriteria = current.criteria.filter(
    (item) => item.pending.trim().length > 0,
  ).length;
  return (
    <section aria-label="场景详情">
      <SceneSelect
        scenes={scenes.data.items}
        current={scene_id}
        onChange={(value) =>
          navigate(
            value === ""
              ? "/B03"
              : `/B03?scene=${encodeURIComponent(value)}`,
          )
        }
      />
      <div className="metric-grid">
        <Metric
          label="原就绪评分"
          value={
            current.latest_score === null
              ? "未评分"
              : `${current.latest_score} / 100`
          }
          note="原登记评分，评审记录独立追加"
        />
        <Metric
          label="当前发布版本"
          value={current.published_version}
          note="范围与责任"
        />
        <Metric
          label="月度预算"
          value={current.budget === null ? "未登记" : `¥${current.budget}`}
          note="原场景预算口径"
        />
        <Metric
          label="验收条件"
          value={`${current.criteria.length} 项`}
          note={`${pendingCriteria} 项待处理`}
        />
      </div>
      <div className="grid-two">
        <Panel title="业务目标与接入">
          <p>{current.objective}</p>
          <Facts
            fields={{
              场景: current.scene_id,
              业务入口: current.system,
              责任人: current.owner_name,
              批准范围: current.scope,
              原证据引用: current.evidence_refs.join("、"),
              原状态: current.status_label,
              准入状态: current.readiness_label,
              缺失条件:
                current.readiness_missing.length === 0
                  ? "无"
                  : current.readiness_missing.join("；"),
            }}
          />
          <div className="form-actions">
            <Link className="button primary" to="/E01">
              查看业务工作区
            </Link>
            <Link className="button" to="/D04">
              查看项目发布检查
            </Link>
          </div>
        </Panel>
        <Panel title="原验收条件与未完成项">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">核查条件</th>
                  <th scope="col">已登记结果</th>
                  <th scope="col">待处理事项</th>
                </tr>
              </thead>
              <tbody>
                {current.criteria.map((criterion) => (
                  <tr key={criterion.condition}>
                    <td>{criterion.condition}</td>
                    <td>{criterion.registered}</td>
                    <td>{criterion.pending}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="固定依赖">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">依赖记录</th>
                  <th scope="col">来源</th>
                </tr>
              </thead>
              <tbody>
                {current.dependencies.map((dependency) => (
                  <tr key={dependency}>
                    <td>{dependency}</td>
                    <td>原场景登记</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="建设操作">
          <div className="form-actions">
            <Link
              className="button"
              to={`/B04?scene=${encodeURIComponent(current.scene_id)}`}
            >
              场景证据
            </Link>
            <Link
              className="button"
              to={`/B05?scene=${encodeURIComponent(current.scene_id)}`}
            >
              场景评分
            </Link>
            <Link
              className="button"
              to={`/B06?scene=${encodeURIComponent(current.scene_id)}`}
            >
              建设计划
            </Link>
            <Link
              className="button"
              to={`/B10?scene=${encodeURIComponent(current.scene_id)}`}
            >
              复审与退出
            </Link>
            <Link className="button" to="/B07">
              用例诊断
            </Link>
            <Link className="button" to="/B09">
              就绪评审
            </Link>
            <Link className="button" to="/B18">
              跨域扩展评审
            </Link>
          </div>
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="建设处理记录">
          {history.data.items.length === 0 ? (
            <p>当前对象尚无新增处理记录。原发布、验收与业务结果按来源展示。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">记录 / 时间</th>
                    <th scope="col">类型</th>
                    <th scope="col">处理内容</th>
                    <th scope="col">登记人</th>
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
                      <td>{item.actor_name}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      <p className="caption">
        评分 {scores.data.total} 条 · 计划 {roadmaps.data.total} 条 · 评审{" "}
        {reviews.data.length} 条 · 退出 {exits.data.total} 条
      </p>
    </section>
  );
}

function Metric({
  label,
  value,
  note,
}: {
  label: string;
  value: string;
  note: string;
}) {
  return (
    <div className="metric">
      <div className="metric-label">{label}</div>
      <div className="metric-number">{value}</div>
      <small>{note}</small>
    </div>
  );
}

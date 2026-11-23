import { useState } from "react";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { Facts, Panel, StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { createAcceptance, idempotencyKey } from "./api";
import { SCENES, TARGET_ENVIRONMENTS, sceneTitle } from "./support";

export function AcceptanceTaskSetPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sceneParam = params.get("scene") ?? "SCENE-REPORT";
  const [sceneId, setSceneId] = useState(sceneParam);
  const [name, setName] = useState("");
  const [approvedScope, setApprovedScope] = useState("广东 128 家门店");
  const [configVersion, setConfigVersion] = useState("v2.4.1");
  const [fixedCount, setFixedCount] = useState("");
  const [targetEnvironment, setTargetEnvironment] = useState("验收环境");
  const [taskSetSource, setTaskSetSource] = useState("");
  const [expectedConditions, setExpectedConditions] = useState("");
  const [verified, setVerified] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const submit = () => {
    setError(null);
    setSaved(null);
    const count = Number.parseInt(fixedCount, 10);
    if (
      name.trim() === "" ||
      approvedScope.trim() === "" ||
      configVersion.trim() === "" ||
      Number.isNaN(count) ||
      taskSetSource.trim() === "" ||
      expectedConditions.trim() === ""
    ) {
      setError(new Error("请填写验收名称、批准范围、配置版本、固定样本数、原样本集位置与预期结果"));
      return;
    }
    if (!verified) {
      setError(new Error("请先核对任务集来源、批准范围和样本数"));
      return;
    }
    setPending(true);
    void createAcceptance(
      api,
      {
        scene_id: sceneId,
        scene_title: sceneTitle(sceneId),
        name: name.trim(),
        approved_scope: approvedScope.trim(),
        config_version: configVersion.trim(),
        fixed_count: count,
        target_environment: targetEnvironment,
        task_set_source: taskSetSource.trim(),
        expected_conditions: expectedConditions.trim(),
      },
      idempotencyKey("create-acceptance"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.acceptance_id);
        navigate(
          `/B13?scene=${encodeURIComponent(view.scene_id)}&acceptance=${encodeURIComponent(view.acceptance_id)}`,
        );
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  return (
    <section aria-label="登记验收任务集">
      <section className="panel panel-pad work7-scope">
        <div>
          <span className="eyebrow">{sceneId} · 场景建设</span>
          <strong>{sceneTitle(sceneId)}</strong>
          <p>登记固定验收任务集、批准范围与目标环境。</p>
        </div>
        <label className="field">
          切换场景
          <select
            value={sceneId}
            onChange={(event) => {
              setSceneId(event.target.value);
              navigate(`/B12?scene=${encodeURIComponent(event.target.value)}`);
            }}
          >
            {SCENES.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title}
              </option>
            ))}
          </select>
        </label>
      </section>
      <div className="section-space grid-two">
        <Panel title="任务集范围">
          <Facts
            fields={{
              负责人: context.principal_id,
              批准范围: approvedScope || "未登记",
              配置版本: configVersion || "未登记",
              目标环境: targetEnvironment,
            }}
          />
        </Panel>
        <Panel title="登记验收任务集">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="form-grid">
              <label className="field">
                验收名称
                <input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                批准范围
                <input
                  value={approvedScope}
                  onChange={(event) => setApprovedScope(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                配置版本
                <input
                  value={configVersion}
                  onChange={(event) => setConfigVersion(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                固定样本数
                <input
                  type="number"
                  min={0}
                  value={fixedCount}
                  onChange={(event) => setFixedCount(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                目标环境
                <select
                  value={targetEnvironment}
                  onChange={(event) => setTargetEnvironment(event.target.value)}
                >
                  {TARGET_ENVIRONMENTS.map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </label>
            </div>
            <label className="field">
              原样本集位置与用途授权
              <textarea
                rows={2}
                value={taskSetSource}
                onChange={(event) => setTaskSetSource(event.target.value)}
                required
              />
            </label>
            <label className="field">
              预期结果、正常与异常条件
              <textarea
                rows={2}
                value={expectedConditions}
                onChange={(event) => setExpectedConditions(event.target.value)}
                required
              />
            </label>
            <label className="review-checks">
              <input
                type="checkbox"
                checked={verified}
                onChange={(event) => setVerified(event.target.checked)}
                required
              />
              已核对任务集来源、批准范围和样本数
            </label>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={pending}>
                保存待执行任务集
              </button>
              <Link className="button" to="/B11">
                返回独立验收
              </Link>
            </div>
          </form>
        </Panel>
      </div>
      {pending ? (
        <StatusPanel state="waiting">
          <p>正在保存</p>
        </StatusPanel>
      ) : null}
      {saved !== null ? (
        <StatusPanel state="waiting">
          <p>任务集已保存：{saved}</p>
        </StatusPanel>
      ) : null}
      {error !== null ? <ErrorPanel error={error} /> : null}
    </section>
  );
}

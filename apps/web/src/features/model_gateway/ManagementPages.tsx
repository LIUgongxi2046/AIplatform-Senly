import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  CapabilityEnableInput,
  ModelCreateInput,
  ModelDisableInput,
  ModelVerificationReviewDecision,
} from "@senly/contracts/capabilities";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import { Facts, Panel, Pill, StatusPanel } from "../../components/screen";
import { ConfirmationDialog } from "../../components/screen/ConfirmationDialog";
import { getRun } from "../runtime/api";
import { stateLabel } from "../runtime/common";
import {
  createModel,
  disableModel,
  enableModel,
  exitModel,
  listRotations,
  listModels,
  listVerifications,
  listVerificationProfiles,
  readModel,
  readVerificationReview,
  startVerification,
  submitVerificationReview,
  recoverRotation,
  rotateCredential,
  updateModel,
  verifyRotation,
  type CredentialRotation,
} from "./api";
import { formatTime, statusNames, verificationNames } from "./labels";

type Props = ScreenProps;

function useModelId(params: URLSearchParams): string | null {
  return params.get("model");
}

function MissingModel() {
  return (
    <StatusPanel state="empty">
      <p>请先从模型目录选择模型。</p>
      <Link className="button" to="/M01">
        返回模型服务
      </Link>
    </StatusPanel>
  );
}

function useModel(
  api: Props["api"],
  context: Props["context"],
  id: string | null,
) {
  return useQuery({
    queryKey: resourceKey(context, "model", { id }),
    enabled: id !== null && id !== "",
    queryFn: ({ signal }) => {
      if (!id) throw new Error("请选择模型");
      return readModel(api, id, signal);
    },
  });
}

function ModelState({
  model,
}: {
  model: NonNullable<ReturnType<typeof useModel>["data"]>;
}) {
  return (
    <div className="state-strip">
      <strong>{model.name}</strong>
      <code>
        {model.model_id} · 配置版本 {model.revision}
      </code>
      <Pill value={statusNames[model.status]} />
      <span>
        资源版本 {model.version} · {model.definition.provider} ·{" "}
        {model.definition.region}
      </span>
    </div>
  );
}

function VerificationRun({
  api,
  context,
  runId,
}: Pick<Props, "api" | "context"> & { runId: string }) {
  const run = useQuery({
    queryKey: resourceKey(context, "model-verification-run", { runId }),
    queryFn: ({ signal }) => getRun(api, runId, signal),
  });
  if (run.isPending) return <StatusPanel state="loading" />;
  if (run.isError) return <ErrorPanel error={run.error} />;
  if (
    run.data.run_id !== runId ||
    run.data.environment_id !== context.environment_id ||
    run.data.organization_id !== context.organization_id
  )
    return <StatusPanel state="error">运行记录与当前范围不一致。</StatusPanel>;
  return (
    <span>
      {run.data.execution_state === "Cancelled"
        ? "运行已取消"
        : stateLabel(run.data.execution_state)}
    </span>
  );
}

export function ModelRegistrationPage({ api, context, params }: Props) {
  const modelId = useModelId(params);
  const model = useModel(api, context, modelId);
  if (!modelId) return <ModelRegistrationForm api={api} context={context} />;
  if (model.isPending) return <StatusPanel state="loading" />;
  if (model.isError) return <ErrorPanel error={model.error} />;
  if (
    model.data.model_id !== modelId ||
    model.data.environment_id !== context.environment_id ||
    model.data.organization_id !== context.organization_id
  ) {
    return <StatusPanel state="error">模型记录与当前范围不一致。</StatusPanel>;
  }
  return (
    <ModelRegistrationForm
      key={`${modelId}:${model.data.version}`}
      api={api}
      context={context}
      model={model.data}
    />
  );
}

function ModelRegistrationForm({
  api,
  context,
  model,
}: Pick<Props, "api" | "context"> & {
  model?: NonNullable<ReturnType<typeof useModel>["data"]>;
}) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [fields, setFields] = useState({
    name: model?.name ?? "",
    provider: model?.definition.provider ?? "",
    model_version: model?.definition.model_version ?? "",
    endpoint_ref: model?.definition.endpoint_ref ?? "",
    credential_ref: model?.definition.credential_ref ?? "",
    auth_policy_ref: model?.definition.auth_policy_ref ?? "",
    region: model?.definition.region ?? "华南一区",
    capability: model?.definition.capabilities[0].name ?? "LLM",
    input_schema_ref: model?.definition.capabilities[0].input_schema_ref ?? "",
    output_schema_ref:
      model?.definition.capabilities[0].output_schema_ref ?? "",
    capability_limits_ref: model?.definition.capabilities[0].limits_ref ?? "",
    input_limits_ref: model?.definition.input_limits_ref ?? "",
    output_limits_ref: model?.definition.output_limits_ref ?? "",
    usage_schema_ref: model?.definition.usage_schema_ref ?? "",
    usage_mapping_ref: model?.definition.usage_mapping_ref ?? "",
    pricing_version: model?.definition.pricing_version ?? "",
    native_unit: model?.definition.native_unit ?? "token",
    data_policy_ref: model?.definition.data_policy_ref ?? "",
    retention_policy_id: model?.definition.retention_policy_id ?? "",
    service_objective_ref: model?.definition.service_objective_ref ?? "",
    timeout_ms: String(model?.definition.timeout_ms ?? 120000),
  });
  const create = useMutation({
    mutationFn: async () => {
      const input: ModelCreateInput = {
        name: fields.name.trim(),
        owner_id: model?.owner_id ?? context.principal_id,
        definition: {
          provider: fields.provider.trim(),
          model_version: fields.model_version.trim(),
          endpoint_ref: fields.endpoint_ref,
          region: fields.region.trim(),
          credential_ref: fields.credential_ref,
          auth_policy_ref: fields.auth_policy_ref,
          capabilities: [
            {
              name: fields.capability,
              input_schema_ref: fields.input_schema_ref,
              output_schema_ref: fields.output_schema_ref,
              limits_ref: fields.capability_limits_ref,
            },
            ...(model?.definition.capabilities.slice(1) ?? []),
          ],
          input_limits_ref: fields.input_limits_ref,
          output_limits_ref: fields.output_limits_ref,
          usage_schema_ref: fields.usage_schema_ref,
          usage_mapping_ref: fields.usage_mapping_ref,
          pricing_version: fields.pricing_version,
          native_unit: fields.native_unit,
          data_policy_ref: fields.data_policy_ref,
          retention_policy_id: fields.retention_policy_id,
          service_objective_ref: fields.service_objective_ref,
          timeout_ms: Number(fields.timeout_ms),
        },
      };
      if (model)
        return updateModel(
          api,
          model.model_id,
          input,
          model.version,
          crypto.randomUUID(),
          new AbortController().signal,
        );
      return createModel(
        api,
        input,
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async (model) => {
      await client.invalidateQueries({ queryKey: ["model-directory"] });
      navigate(`/M03?model=${encodeURIComponent(model.model_id)}`);
    },
  });
  return (
    <section className="cap4-page" aria-label="模型登记">
      {model && (
        <Panel title="当前对象">
          <ModelState model={model} />
        </Panel>
      )}
      <Panel title={model ? "模型登记" : "登记新模型"}>
        <form
          className="form-grid"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          {(
            [
              ["name", "模型名称", "text"],
              ["provider", "提供方", "text"],
              ["model_version", "模型版本", "text"],
              ["endpoint_ref", "端点标识（UUID）", "text"],
              ["credential_ref", "凭证引用（UUID）", "text"],
              ["auth_policy_ref", "鉴权策略（UUID）", "text"],
              ["region", "区域", "text"],
              ["pricing_version", "计价版本（UUID）", "text"],
              ["native_unit", "原生计量单位", "text"],
              ["timeout_ms", "超时（毫秒）", "number"],
            ] as const
          ).map(([name, label, type]) => (
            <label className="field" key={name}>
              {label}
              <input
                required
                type={type}
                value={fields[name]}
                onChange={(event) =>
                  setFields({ ...fields, [name]: event.target.value })
                }
              />
            </label>
          ))}
          <label className="field">
            能力
            <select
              value={fields.capability}
              onChange={(event) =>
                setFields({ ...fields, capability: event.target.value })
              }
            >
              {["LLM", "Embedding", "Vision", "Reranker"].map((value) => (
                <option key={value}>{value}</option>
              ))}
            </select>
          </label>
          {(
            [
              ["input_schema_ref", "能力输入 Schema（UUID）"],
              ["output_schema_ref", "能力输出 Schema（UUID）"],
              ["capability_limits_ref", "能力限制（UUID）"],
              ["input_limits_ref", "输入上限（UUID）"],
              ["output_limits_ref", "输出上限（UUID）"],
              ["usage_schema_ref", "用量 Schema（UUID）"],
              ["usage_mapping_ref", "用量映射（UUID）"],
              ["data_policy_ref", "数据策略（UUID）"],
              ["retention_policy_id", "保留策略（UUID）"],
              ["service_objective_ref", "服务目标（UUID）"],
            ] as const
          ).map(([name, label]) => (
            <label className="field" key={name}>
              {label}
              <input
                required
                value={fields[name]}
                onChange={(event) =>
                  setFields({ ...fields, [name]: event.target.value })
                }
              />
            </label>
          ))}
          <div className="form-actions">
            <button
              className="button primary"
              type="submit"
              disabled={create.isPending}
            >
              保存登记
            </button>
            <Link className="button" to="/M01">
              返回模型服务
            </Link>
          </div>
        </form>
        {create.isError && <ErrorPanel error={create.error} />}
        {create.isSuccess && (
          <div className="cap4-note">
            <div>
              <strong>登记已保存</strong>
              <p>草稿模型需要实际验证通过后才能启用。</p>
            </div>
            <Pill value="草稿" />
          </div>
        )}
      </Panel>
    </section>
  );
}

export function ModelVerificationPage({ api, context, params }: Props) {
  const navigate = useNavigate();
  const modelId = useModelId(params);
  const model = useModel(api, context, modelId);
  const client = useQueryClient();
  const verifications = useQuery({
    queryKey: resourceKey(context, "model-verifications", { modelId }),
    enabled: modelId !== null,
    queryFn: async ({ signal }) => {
      if (!modelId) throw new Error("请选择模型");
      const items = await listVerifications(api, modelId, signal);
      if (
        items.some(
          (item) =>
            item.environment_id !== context.environment_id ||
            item.organization_id !== context.organization_id ||
            item.resource_kind !== "MODEL" ||
            item.resource_id !== modelId,
        )
      ) {
        throw new Error("验证记录与当前模型范围不一致");
      }
      return items;
    },
  });
  const profiles = useQuery({
    queryKey: resourceKey(context, "model-verification-profiles", { modelId }),
    enabled: modelId !== null,
    queryFn: ({ signal }) =>
      listVerificationProfiles(
        api,
        context.environment_id,
        context.organization_id,
        signal,
      ),
  });
  const [profileId, setProfileId] = useState("");
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID());
  const reviewId = params.get("verification") ?? "";
  const [reviewDecision, setReviewDecision] =
    useState<ModelVerificationReviewDecision>("CONFIRM");
  const [reviewReason, setReviewReason] = useState("");
  const [reviewConfirmed, setReviewConfirmed] = useState(false);
  const [reviewKey, setReviewKey] = useState(() => crypto.randomUUID());
  const selectedReview = verifications.data?.find((item) => item.verification_id === reviewId);
  const review = useQuery({
    queryKey: resourceKey(context, "model-verification-review", { modelId, reviewId }),
    enabled: modelId !== null && selectedReview !== undefined,
    queryFn: async ({ signal }) => {
      if (!modelId || !selectedReview) throw new Error("请选择验证记录");
      const value = await readVerificationReview(api, modelId, selectedReview.verification_id, signal);
      if (
        value.environment_id !== context.environment_id ||
        value.organization_id !== context.organization_id ||
        value.model_id !== modelId ||
        value.verification_id !== selectedReview.verification_id ||
        value.run_id !== selectedReview.run_id ||
        value.revision !== selectedReview.revision
      ) throw new Error("复核记录与当前验证范围不一致");
      return value;
    },
  });
  const availableProfiles = (profiles.data ?? []).filter(
    (item) =>
      item.definition.model_id === modelId &&
      item.definition.model_revision === model.data?.revision &&
      item.definition.scope_ref === context.organization_id &&
      item.definition.purpose === context.purpose,
  );
  const record = useMutation({
    mutationFn: async () => {
      if (!modelId || !model.data) throw new Error("请选择模型");
      const profile = availableProfiles.find((item) => item.id === profileId);
      if (!profile) throw new Error("请选择当前可读取的验证配置");
      return startVerification(
        api,
        modelId,
        {
          revision: model.data.revision,
          profile_ref: profile.id,
          input_ref: profile.definition.input_ref,
          scope_ref: profile.definition.scope_ref,
          budget_scope_id: profile.definition.budget_scope_id,
        },
        model.data.version,
        requestKey,
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      setRequestKey(crypto.randomUUID());
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model", { id: modelId }),
      });
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model-verifications", { modelId }),
      });
    },
  });
  const submitReview = useMutation({
    mutationFn: async () => {
      if (!modelId || !model.data || !selectedReview) throw new Error("请选择验证记录");
      if (!reviewReason.trim()) throw new Error("请填写处理依据");
      if (reviewDecision === "CONFIRM" && !reviewConfirmed) throw new Error("请先完成核对");
      const value = await submitVerificationReview(
        api,
        modelId,
        selectedReview.verification_id,
        {
          verification_id: selectedReview.verification_id,
          decision: reviewDecision,
          reason: reviewReason,
          confirmed: reviewConfirmed,
          expected_version: model.data.version,
        },
        reviewKey,
        new AbortController().signal,
      );
      if (
        value.environment_id !== context.environment_id ||
        value.organization_id !== context.organization_id ||
        value.model_id !== modelId ||
        value.verification_id !== selectedReview.verification_id ||
        value.run_id !== selectedReview.run_id ||
        value.revision !== selectedReview.revision
      ) throw new Error("复核回执与当前验证范围不一致");
      return value;
    },
    onSuccess: async () => {
      setReviewKey(crypto.randomUUID());
      await client.invalidateQueries({ queryKey: resourceKey(context, "model", { id: modelId }) });
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model-verification-review", { modelId, reviewId }),
      });
    },
  });
  if (!modelId) return <MissingModel />;
  return (
    <section className="cap4-page" aria-label="模型验证">
      <button
        type="button"
        className="button"
        disabled={
          model.isFetching || verifications.isFetching || profiles.isFetching
        }
        onClick={() => {
          void model.refetch();
          void verifications.refetch();
          void profiles.refetch();
        }}
      >
        刷新验证记录
      </button>
      {model.isPending && <StatusPanel state="loading" />}
      {model.isError && <ErrorPanel error={model.error} />}
      {model.data && <ModelState model={model.data} />}
      {model.data && (
        <div className="cap4-grid section-space">
          <section>
            <Panel title="原始记录">
              <Facts
                fields={{
                  模型服务: model.data.name,
                  模型编号: model.data.model_id,
                  配置版本: model.data.revision,
                  提供方: model.data.definition.provider,
                  区域: model.data.definition.region,
                  验证状态: verificationNames[model.data.verification_state],
                  验证记录: model.data.verification_ref ?? "尚无验证",
                  价格规则: model.data.definition.pricing_version,
                  原生单位: model.data.definition.native_unit,
                  超时: `${model.data.definition.timeout_ms} ms`,
                }}
              />
            </Panel>
          </section>
          <aside>
            <Panel title="核查结果">
              {verifications.data && verifications.data.length === 0 && (
                <div className="cap4-empty">当前模型还没有验证记录。</div>
              )}
              {verifications.data && verifications.data.length > 0 && (
                <div className="table-wrap">
                  <table className="cap4-table">
                    <thead>
                      <tr>
                        <th>验证记录</th>
                        <th>配置版本</th>
                        <th>状态</th>
                        <th>调用</th>
                        <th>运行与结果</th>
                      </tr>
                    </thead>
                    <tbody>
                      {verifications.data.map((item) => (
                        <tr key={item.verification_id}>
                          <td>
                            <code>{item.verification_id}</code>
                          </td>
                          <td>{item.revision}</td>
                          <td>
                            <Pill value={item.status} />
                          </td>
                          <td>
                            {item.call_ids.length === 0
                              ? "尚无调用"
                              : item.call_ids.map((callId) => (
                                  <p key={callId}>
                                    <Link
                                      to={`/U04?call=${encodeURIComponent(callId)}`}
                                    >
                                      {callId}
                                    </Link>
                                  </p>
                                ))}
                          </td>
                          <td>
                            <Link
                              to={`/R02?run=${encodeURIComponent(item.run_id)}`}
                            >
                              查看运行
                            </Link>
                            <VerificationRun
                              api={api}
                              context={context}
                              runId={item.run_id}
                            />
                            <span>{item.result_ref ?? "结果尚未生成"}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {verifications.data?.map((item) => (
                <section
                  key={item.verification_id}
                  aria-label={`验证检查 ${item.verification_id}`}
                >
                  <h3>检查记录</h3>
                  {item.checks.length === 0 && <p>当前没有检查记录。</p>}
                  {item.checks.map((check) => (
                    <div key={check.check_id}>
                      <strong>{check.check_id}</strong>{" "}
                      <Pill value={check.status} />
                      <p>
                        检查时间：
                        {check.checked_at
                          ? formatTime(check.checked_at)
                          : "尚未检查"}
                      </p>
                      <p>
                        依据：
                        {check.evidence_refs.length
                          ? check.evidence_refs.join("、")
                          : "尚无依据"}
                      </p>
                    </div>
                  ))}
                </section>
              ))}
              {verifications.isError && (
                <ErrorPanel error={verifications.error} />
              )}
            </Panel>
            <Panel title="执行验证">
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  record.mutate();
                }}
              >
                <label className="field">
                  验证配置
                  <select
                    required
                    value={profileId}
                    onChange={(event) => {
                      setProfileId(event.target.value);
                      setRequestKey(crypto.randomUUID());
                    }}
                  >
                    <option value="">请选择已发布配置</option>
                    {availableProfiles.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.definition.name}
                      </option>
                    ))}
                  </select>
                </label>
                {profiles.isPending && <StatusPanel state="loading" />}
                {profiles.isError && <ErrorPanel error={profiles.error} />}
                {profiles.data && availableProfiles.length === 0 && (
                  <p>当前范围没有适用于此模型版本的已发布验证配置。</p>
                )}
                <div className="form-actions">
                  <button
                    className="button primary"
                    type="submit"
                    disabled={record.isPending || !profileId}
                  >
                    执行验证
                  </button>
                </div>
              </form>
              {record.isError && <ErrorPanel error={record.error} />}
            </Panel>
            <Panel title="复核意见">
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  submitReview.mutate();
                }}
              >
                <label className="field">
                  验证记录
                  <select
                    required
                    disabled={submitReview.isPending}
                    value={selectedReview ? reviewId : ""}
                    onChange={(event) => {
                      const next = new URLSearchParams(params);
                      const nextReview = event.target.value;
                      if (nextReview) next.set("verification", nextReview);
                      else next.delete("verification");
                      setReviewDecision("CONFIRM");
                      setReviewReason("");
                      setReviewConfirmed(false);
                      setReviewKey(crypto.randomUUID());
                      navigate(`/M03?${next.toString()}`, { replace: true });
                    }}
                  >
                    <option value="">请选择验证记录</option>
                    {verifications.data?.map((item) => (
                      <option key={item.verification_id} value={item.verification_id}>
                        {item.verification_id} · {verificationNames[item.status]}
                      </option>
                    ))}
                  </select>
                </label>
                {reviewId && verifications.isSuccess && !selectedReview && (
                  <p role="status">当前模型范围内无法读取所选验证记录。</p>
                )}
                {review.isPending && selectedReview && <StatusPanel state="loading" />}
                {review.isError && !(review.error instanceof ApiError && review.error.status === 404) && (
                  <ErrorPanel error={review.error} />
                )}
                {review.isError && review.error instanceof ApiError && review.error.status === 404 && (
                  <p>当前验证没有人工复核记录。</p>
                )}
                {review.data && (
                  <Facts fields={{
                    处理决定: review.data.decision,
                    处理依据: review.data.reason,
                    复核员工: review.data.actor_id,
                    记录时间: formatTime(review.data.created_at),
                  }} />
                )}
                <label className="field">
                  处理决定
                  <select
                    value={reviewDecision}
                    onChange={(event) => {
                      setReviewDecision(event.target.value as ModelVerificationReviewDecision);
                      setReviewKey(crypto.randomUUID());
                    }}
                  >
                    <option value="CONFIRM">确认当前记录</option>
                    <option value="RETURN">退回补充材料</option>
                    <option value="DEFER">暂缓处理</option>
                  </select>
                </label>
                <label className="field">
                  处理依据
                  <textarea
                    required
                    value={reviewReason}
                    onChange={(event) => {
                      setReviewReason(event.target.value);
                      setReviewKey(crypto.randomUUID());
                    }}
                  />
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={reviewConfirmed}
                    onChange={(event) => {
                      setReviewConfirmed(event.target.checked);
                      setReviewKey(crypto.randomUUID());
                    }}
                  />
                  已核对当前对象、资料版本与授权范围
                </label>
                <div className="form-actions">
                  <button
                    className="button primary"
                    type="submit"
                    disabled={submitReview.isPending || !selectedReview}
                  >
                    保存复核意见
                  </button>
                </div>
              </form>
              {submitReview.isError && <ErrorPanel error={submitReview.error} />}
            </Panel>
            <Panel title="验证边界">
              <p>
                通过结果必须关联确切配置版本、实际发送与原生用量记录。验证通过后仍需单独启用。
              </p>
              <Link
                className="button"
                to={`/M05?model=${encodeURIComponent(modelId ?? "")}`}
              >
                版本与启用
              </Link>
            </Panel>
          </aside>
        <div className="section-space span-full">
          <Panel title="当前服务与核查记录">
            <ModelState model={model.data} />
            <div className="table-wrap">
              <table className="cap4-table">
                <thead>
                  <tr><th>核查项</th><th>记录</th><th>状态</th></tr>
                </thead>
                <tbody>
                  <tr><td>版本绑定</td><td>{model.data.model_id} / {model.data.revision}</td><td>{statusNames[model.data.status]}</td></tr>
                  <tr><td>凭证范围</td><td>{model.data.definition.credential_ref} / {model.data.definition.region}</td><td>按当前权限核查</td></tr>
                  <tr><td>预算与计量</td><td>{model.data.definition.pricing_version}</td><td>按原调用记录读取</td></tr>
                  <tr><td>启用条件</td><td>{verificationNames[model.data.verification_state]}</td><td>启用需要独立决定</td></tr>
                </tbody>
              </table>
            </div>
            <div className="form-actions">
              <Link className="button" to={`/M04?model=${encodeURIComponent(modelId)}`}>
                查看完整服务详情
              </Link>
              <Link className="button" to="/M01">切换服务</Link>
              <Link className="button" to="/J04">查看评估证据</Link>
            </div>
          </Panel>
        </div>
        </div>
      )}
    </section>
  );
}

export function ModelEnablePage({ api, context, params }: Props) {
  const modelId = useModelId(params);
  const model = useModel(api, context, modelId);
  const client = useQueryClient();
  const verifications = useQuery({
    queryKey: resourceKey(context, "model-verifications", { modelId }),
    enabled: modelId !== null,
    queryFn: () => {
      if (!modelId) throw new Error("请选择模型");
      return listVerifications(api, modelId, new AbortController().signal);
    },
  });
  const [versionFields, setVersionFields] = useState({
    model_version: "",
    input_limits_ref: "",
    output_limits_ref: "",
    pricing_version: "",
    timeout_ms: "",
  });
  const [enabledFields, setEnabledFields] = useState({
    verification_ref: "",
    scope_ref: "",
    policy_ref: "",
    reason: "",
  });
  const update = useMutation({
    mutationFn: async () => {
      if (!modelId || !model.data) throw new Error("请选择模型");
      const changed = {
        ...model.data.definition,
        model_version:
          versionFields.model_version || model.data.definition.model_version,
        input_limits_ref:
          versionFields.input_limits_ref ||
          model.data.definition.input_limits_ref,
        output_limits_ref:
          versionFields.output_limits_ref ||
          model.data.definition.output_limits_ref,
        pricing_version:
          versionFields.pricing_version ||
          model.data.definition.pricing_version,
        timeout_ms: versionFields.timeout_ms
          ? Number(versionFields.timeout_ms)
          : model.data.definition.timeout_ms,
      };
      return updateModel(
        api,
        modelId,
        { definition: changed },
        model.data.version,
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model", { id: modelId }),
      });
    },
  });
  const enable = useMutation({
    mutationFn: async () => {
      if (!modelId || !model.data) throw new Error("请选择模型");
      const input: CapabilityEnableInput = {
        revision: model.data.revision,
        verification_ref: enabledFields.verification_ref,
        scope_ref: enabledFields.scope_ref,
        policy_ref: enabledFields.policy_ref,
        reason: enabledFields.reason,
      };
      return enableModel(
        api,
        modelId,
        input,
        model.data.version,
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model", { id: modelId }),
      });
    },
  });
  if (!modelId) return <MissingModel />;
  return (
    <section className="cap4-page" aria-label="启用与版本更新">
      {model.isPending && <StatusPanel state="loading" />}
      {model.isError && <ErrorPanel error={model.error} />}
      {model.data && <ModelState model={model.data} />}
      {model.data && (
        <div className="cap4-grid section-space">
          <section>
            <Panel title="新配置版本">
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  update.mutate();
                }}
              >
                <label className="field">
                  新模型版本
                  <input
                    placeholder={model.data.definition.model_version}
                    value={versionFields.model_version}
                    onChange={(event) =>
                      setVersionFields({
                        ...versionFields,
                        model_version: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  输入上限引用
                  <input
                    placeholder={model.data.definition.input_limits_ref}
                    value={versionFields.input_limits_ref}
                    onChange={(event) =>
                      setVersionFields({
                        ...versionFields,
                        input_limits_ref: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  输出上限引用
                  <input
                    placeholder={model.data.definition.output_limits_ref}
                    value={versionFields.output_limits_ref}
                    onChange={(event) =>
                      setVersionFields({
                        ...versionFields,
                        output_limits_ref: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  计价版本
                  <input
                    placeholder={model.data.definition.pricing_version}
                    value={versionFields.pricing_version}
                    onChange={(event) =>
                      setVersionFields({
                        ...versionFields,
                        pricing_version: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  超时（毫秒）
                  <input
                    type="number"
                    placeholder={String(model.data.definition.timeout_ms)}
                    value={versionFields.timeout_ms}
                    onChange={(event) =>
                      setVersionFields({
                        ...versionFields,
                        timeout_ms: event.target.value,
                      })
                    }
                  />
                </label>
                <div className="form-actions">
                  <button
                    className="button"
                    type="submit"
                    disabled={update.isPending}
                  >
                    保存新配置版本
                  </button>
                </div>
              </form>
              {update.isError && <ErrorPanel error={update.error} />}
            </Panel>
            <Panel title="验证记录">
              <div className="cap4-links">
                {(verifications.data ?? []).map((item) => (
                  <button
                    key={item.verification_id}
                    className="text-button"
                    type="button"
                    onClick={() =>
                      setEnabledFields({
                        ...enabledFields,
                        verification_ref: item.verification_id,
                      })
                    }
                  >
                    {item.verification_id} · {item.status}
                  </button>
                ))}
                {verifications.data?.length === 0 && (
                  <span>当前模型还没有验证记录。</span>
                )}
              </div>
            </Panel>
          </section>
          <aside>
            <Panel title="确认启用">
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  enable.mutate();
                }}
              >
                <label className="field">
                  验证记录（UUID）
                  <input
                    required
                    value={enabledFields.verification_ref}
                    onChange={(event) =>
                      setEnabledFields({
                        ...enabledFields,
                        verification_ref: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  使用范围（UUID）
                  <input
                    required
                    value={enabledFields.scope_ref}
                    onChange={(event) =>
                      setEnabledFields({
                        ...enabledFields,
                        scope_ref: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  策略版本（UUID）
                  <input
                    required
                    value={enabledFields.policy_ref}
                    onChange={(event) =>
                      setEnabledFields({
                        ...enabledFields,
                        policy_ref: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  启用依据
                  <textarea
                    required
                    rows={3}
                    value={enabledFields.reason}
                    onChange={(event) =>
                      setEnabledFields({
                        ...enabledFields,
                        reason: event.target.value,
                      })
                    }
                  />
                </label>
                <div className="form-actions">
                  <button
                    className="button primary"
                    type="submit"
                    disabled={enable.isPending}
                  >
                    确认启用
                  </button>
                </div>
              </form>
              {enable.isError && <ErrorPanel error={enable.error} />}
            </Panel>
          </aside>
        </div>
      )}
    </section>
  );
}

function ExitForm({
  mode,
  api,
  context,
  params,
}: Props & { mode: "NORMAL_EXIT" | "EMERGENCY" }) {
  const modelId = useModelId(params);
  const model = useModel(api, context, modelId);
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [fields, setFields] = useState({
    effective_at: "",
    scope_ref: "",
    policy_ref: "",
    impact_snapshot_ref: "",
    existing_run_set_ref: "",
    continuation_policy_ref: "",
    owner_id: "",
    reason: "",
  });
  const submit = useMutation({
    mutationFn: async () => {
      if (!modelId || !model.data) throw new Error("请选择模型");
      const input: ModelDisableInput = {
        revision: model.data.revision,
        mode,
        scope_ref: fields.scope_ref,
        policy_ref: fields.policy_ref,
        impact_snapshot_ref: fields.impact_snapshot_ref,
        effective_at:
          mode === "NORMAL_EXIT" && fields.effective_at
            ? new Date(fields.effective_at).toISOString()
            : null,
        existing_run_set_ref:
          mode === "NORMAL_EXIT" ? fields.existing_run_set_ref : null,
        continuation_policy_ref:
          mode === "NORMAL_EXIT" ? fields.continuation_policy_ref : null,
        owner_id: fields.owner_id || context.principal_id,
        reason: fields.reason,
      };
      return mode === "NORMAL_EXIT"
        ? exitModel(
            api,
            modelId,
            input,
            model.data.version,
            crypto.randomUUID(),
            new AbortController().signal,
          )
        : disableModel(
            api,
            modelId,
            input,
            model.data.version,
            crypto.randomUUID(),
            new AbortController().signal,
          );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model", { id: modelId }),
      });
      setConfirming(false);
    },
  });
  if (!modelId) return <MissingModel />;
  return (
    <section
      className="cap4-page"
      aria-label={mode === "NORMAL_EXIT" ? "模型退出" : "紧急停用"}
    >
      {model.isPending && <StatusPanel state="loading" />}
      {model.isError && <ErrorPanel error={model.error} />}
      {model.data && <ModelState model={model.data} />}
      {model.data && (
        <div className="cap4-grid section-space">
          <section>
            <Panel title="当前服务与核查记录">
              <Facts
                fields={{
                  生命周期: statusNames[model.data.status],
                  影响应用: model.data.impact_snapshot_ref ?? "未登记影响快照",
                  存量Run: "按当前绑定与运行记录核查",
                  退出计划: model.data.exit_plan?.effective_at ?? "未登记",
                  凭证引用: model.data.definition.credential_ref,
                  价格规则: model.data.definition.pricing_version,
                }}
              />
            </Panel>
            {mode === "NORMAL_EXIT" && (
              <Panel title="存量与生效边界">
                <p>
                  正常退出只允许清单内既有 Run
                  按当前权限调用至生效时间；超时步骤必须终止，不能自动改用其他模型。
                </p>
              </Panel>
            )}
            {mode === "EMERGENCY" && (
              <Panel title="停用影响">
                <p>
                  紧急停用立即拒绝全部新调用；已发出的请求保留原发送、结果未知与费用记录，仍按原回执核查。
                </p>
              </Panel>
            )}
          </section>
          <aside>
            <Panel title={mode === "NORMAL_EXIT" ? "确认退出" : "确认停用"}>
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  setConfirming(true);
                }}
              >
                {mode === "NORMAL_EXIT" && (
                  <>
                    <label className="field">
                      生效日期
                      <input
                        required
                        type="datetime-local"
                        value={fields.effective_at}
                        onChange={(event) =>
                          setFields({
                            ...fields,
                            effective_at: event.target.value,
                          })
                        }
                      />
                    </label>
                    <label className="field">
                      存量 Run 集合（UUID）
                      <input
                        required
                        value={fields.existing_run_set_ref}
                        onChange={(event) =>
                          setFields({
                            ...fields,
                            existing_run_set_ref: event.target.value,
                          })
                        }
                      />
                    </label>
                    <label className="field">
                      继续策略（UUID）
                      <input
                        required
                        value={fields.continuation_policy_ref}
                        onChange={(event) =>
                          setFields({
                            ...fields,
                            continuation_policy_ref: event.target.value,
                          })
                        }
                      />
                    </label>
                  </>
                )}
                <label className="field">
                  使用范围（UUID）
                  <input
                    required
                    value={fields.scope_ref}
                    onChange={(event) =>
                      setFields({ ...fields, scope_ref: event.target.value })
                    }
                  />
                </label>
                <label className="field">
                  策略版本（UUID）
                  <input
                    required
                    value={fields.policy_ref}
                    onChange={(event) =>
                      setFields({ ...fields, policy_ref: event.target.value })
                    }
                  />
                </label>
                <label className="field">
                  影响快照（UUID）
                  <input
                    required
                    value={fields.impact_snapshot_ref}
                    onChange={(event) =>
                      setFields({
                        ...fields,
                        impact_snapshot_ref: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  负责人（UUID）
                  <input
                    placeholder={context.principal_id}
                    value={fields.owner_id}
                    onChange={(event) =>
                      setFields({ ...fields, owner_id: event.target.value })
                    }
                  />
                </label>
                <label className="field">
                  原因与依据
                  <textarea
                    required
                    rows={3}
                    value={fields.reason}
                    onChange={(event) =>
                      setFields({ ...fields, reason: event.target.value })
                    }
                  />
                </label>
                <div className="form-actions">
                  <button className="button primary" type="submit">
                    {mode === "NORMAL_EXIT" ? "确认退出" : "确认停用"}
                  </button>
                </div>
              </form>
              {submit.isError && <ErrorPanel error={submit.error} />}
            </Panel>
          </aside>
        </div>
      )}
      {confirming && (
        <dialog open aria-label="确认操作">
          <ConfirmationDialog
            action={mode === "NORMAL_EXIT" ? "模型退出" : "紧急停用"}
            title={model.data?.name ?? "当前模型"}
            operator={context.principal_id}
            scope={context.organization_id}
            danger
            fields={{
              影响范围: model.data?.impact_snapshot_ref ?? "未登记",
              生效方式: mode === "NORMAL_EXIT" ? "按登记时间退出" : "立即停用",
            }}
            onCancel={() => setConfirming(false)}
            onConfirm={() => submit.mutate()}
          />
        </dialog>
      )}
    </section>
  );
}

export function ModelExitPage(props: Props) {
  return <ExitForm {...props} mode="NORMAL_EXIT" />;
}

export function ModelDisablePage(props: Props) {
  return <ExitForm {...props} mode="EMERGENCY" />;
}

export function CredentialRotationPage({ api, context, params }: Props) {
  const modelId = useModelId(params);
  const credentialRef = params.get("credential_ref");
  const model = useModel(api, context, modelId);
  const client = useQueryClient();
  const matchingModels = useQuery({
    queryKey: resourceKey(context, "credential-models", { credentialRef }),
    enabled: Boolean(credentialRef) && !modelId,
    queryFn: async ({ signal }) => {
      const items: Awaited<ReturnType<typeof listModels>>["items"] = [];
      let cursor: string | null = null;
      const visited = new Set<string>();
      do {
        const page = await listModels(api, signal, { cursor });
        if (
          page.items.some(
            (item) =>
              item.environment_id !== context.environment_id ||
              item.organization_id !== context.organization_id,
          )
        ) {
          throw new Error("模型列表与当前范围不一致");
        }
        items.push(
          ...page.items.filter(
            (item) => item.definition.credential_ref === credentialRef,
          ),
        );
        cursor = page.next_cursor;
        if (cursor && visited.has(cursor)) throw new Error("模型目录游标重复");
        if (cursor) visited.add(cursor);
      } while (cursor);
      return items;
    },
    staleTime: 0,
    refetchOnWindowFocus: true,
  });
  const rotations = useQuery({
    queryKey: resourceKey(context, "model-credential-rotations", { modelId }),
    enabled:
      modelId !== null &&
      !model.isError &&
      (!credentialRef ||
        model.data?.definition.credential_ref === credentialRef),
    queryFn: () => {
      if (!modelId) throw new Error("请选择模型");
      return listRotations(api, modelId, new AbortController().signal);
    },
  });
  const [fields, setFields] = useState({
    environment: "PRODUCTION",
    rotation_version: "",
    service_owner: "",
    verification_task: "",
    recovery_condition: "当前版本鉴权、组织范围与路由回归通过",
    reason: "",
  });
  const [selected, setSelected] = useState<CredentialRotation | null>(null);
  const [verification, setVerification] = useState({
    result: "Passed",
    verification_ref: "",
  });
  const [recoverVersion, setRecoverVersion] = useState("");
  const rotate = useMutation({
    mutationFn: async () => {
      if (
        !modelId ||
        !model.data ||
        model.isError ||
        (credentialRef &&
          model.data.definition.credential_ref !== credentialRef)
      )
        throw new Error("请选择当前可读取的关联模型");
      return rotateCredential(
        api,
        modelId,
        {
          model_id: modelId,
          environment: fields.environment as "PRODUCTION" | "TEST",
          credential_ref: model.data.definition.credential_ref,
          rotation_version: fields.rotation_version,
          service_owner: fields.service_owner,
          verification_task: fields.verification_task,
          recovery_condition: fields.recovery_condition,
          reason: fields.reason,
          expected_model_version: model.data.version,
        },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model-credential-rotations", {
          modelId,
        }),
      });
    },
  });
  const verify = useMutation({
    mutationFn: async () => {
      if (!modelId || !selected) throw new Error("请选择轮换记录");
      return verifyRotation(
        api,
        modelId,
        selected.rotation_id,
        {
          expected_version: selected.version,
          result: verification.result as "Passed" | "Failed",
          verification_ref: verification.verification_ref,
        },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model-credential-rotations", {
          modelId,
        }),
      });
    },
  });
  const recover = useMutation({
    mutationFn: async () => {
      if (!modelId || !selected) throw new Error("请选择轮换记录");
      return recoverRotation(
        api,
        modelId,
        selected.rotation_id,
        { expected_version: recoverVersion || selected.version },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model-credential-rotations", {
          modelId,
        }),
      });
    },
  });
  if (!modelId && credentialRef)
    return (
      <section className="cap4-page" aria-label="凭证关联模型">
        <Panel title="选择关联模型">
          <button
            type="button"
            className="button"
            onClick={() => void matchingModels.refetch()}
            disabled={matchingModels.isFetching}
          >
            刷新关联模型
          </button>
          {matchingModels.isFetching && <StatusPanel state="loading" />}
          {matchingModels.isError && (
            <ErrorPanel error={matchingModels.error} />
          )}
          {!matchingModels.isFetching &&
            !matchingModels.isError &&
            matchingModels.data?.length === 0 && (
              <StatusPanel state="empty">
                当前没有可读取的关联模型。
              </StatusPanel>
            )}
          {!matchingModels.isFetching &&
            !matchingModels.isError &&
            matchingModels.data?.map((item) => (
              <p key={item.model_id}>
                <Link
                  to={`/M08?model=${encodeURIComponent(item.model_id)}&credential_ref=${encodeURIComponent(credentialRef)}`}
                >
                  {item.name}
                </Link>
              </p>
            ))}
        </Panel>
      </section>
    );
  if (!modelId) return <MissingModel />;
  if (model.isError) return <ErrorPanel error={model.error} />;
  if (
    credentialRef &&
    model.data &&
    model.data.definition.credential_ref !== credentialRef
  ) {
    return <StatusPanel state="empty">当前模型与凭证引用不匹配。</StatusPanel>;
  }
  return (
    <section className="cap4-page" aria-label="凭证轮换与恢复">
      {model.isPending && <StatusPanel state="loading" />}
      {model.data && <ModelState model={model.data} />}
      {model.data && (
        <div className="cap4-grid section-space">
          <section>
            <Panel title="当前对象">
              <Facts
                fields={{
                  凭证引用: model.data.definition.credential_ref,
                  区域: model.data.definition.region,
                  服务负责人: model.data.owner_id,
                  当前状态: statusNames[model.data.status],
                }}
              />
            </Panel>
            <Panel title="轮换记录">
              {rotations.data && rotations.data.items.length === 0 && (
                <div className="cap4-empty">当前模型还没有凭证轮换记录。</div>
              )}
              {rotations.data && rotations.data.items.length > 0 && (
                <div className="table-wrap">
                  <table className="cap4-table">
                    <thead>
                      <tr>
                        <th>轮换记录</th>
                        <th>环境</th>
                        <th>轮换版本</th>
                        <th>状态</th>
                        <th>验证</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rotations.data.items.map((item) => (
                        <tr key={item.rotation_id}>
                          <td>
                            <code>{item.rotation_id}</code>
                            <small>{formatTime(item.created_at)}</small>
                          </td>
                          <td>{item.definition.environment}</td>
                          <td>{item.definition.rotation_version}</td>
                          <td>
                            <Pill value={item.status} />
                          </td>
                          <td>{item.verification_result ?? "待验证"}</td>
                          <td>
                            <button
                              className="text-button"
                              type="button"
                              onClick={() => {
                                setSelected(item);
                                setRecoverVersion(item.version);
                              }}
                            >
                              选择
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {rotations.isError && <ErrorPanel error={rotations.error} />}
            </Panel>
            {selected && (
              <Panel title={`处理 ${selected.rotation_id}`}>
                <form
                  className="form-grid"
                  onSubmit={(event) => {
                    event.preventDefault();
                    verify.mutate();
                  }}
                >
                  <label className="field">
                    验证结果
                    <select
                      value={verification.result}
                      onChange={(event) =>
                        setVerification({
                          ...verification,
                          result: event.target.value,
                        })
                      }
                    >
                      <option value="Passed">通过</option>
                      <option value="Failed">未通过</option>
                    </select>
                  </label>
                  <label className="field">
                    验证任务（UUID）
                    <input
                      required
                      value={verification.verification_ref}
                      onChange={(event) =>
                        setVerification({
                          ...verification,
                          verification_ref: event.target.value,
                        })
                      }
                    />
                  </label>
                  <div className="form-actions">
                    <button
                      className="button"
                      type="submit"
                      disabled={verify.isPending}
                    >
                      验证当前配置
                    </button>
                    <button
                      className="button primary"
                      type="button"
                      disabled={
                        recover.isPending || selected.status !== "Verified"
                      }
                      onClick={() => recover.mutate()}
                    >
                      恢复启用
                    </button>
                  </div>
                  {verify.isError && <ErrorPanel error={verify.error} />}
                  {recover.isError && <ErrorPanel error={recover.error} />}
                </form>
              </Panel>
            )}
          </section>
          <aside>
            <Panel title="发起轮换">
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  rotate.mutate();
                }}
              >
                <label className="field">
                  环境
                  <select
                    value={fields.environment}
                    onChange={(event) =>
                      setFields({ ...fields, environment: event.target.value })
                    }
                  >
                    <option value="PRODUCTION">生产环境</option>
                    <option value="TEST">测试环境</option>
                  </select>
                </label>
                <label className="field">
                  轮换版本
                  <input
                    required
                    value={fields.rotation_version}
                    onChange={(event) =>
                      setFields({
                        ...fields,
                        rotation_version: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  服务负责人
                  <input
                    required
                    value={fields.service_owner}
                    onChange={(event) =>
                      setFields({
                        ...fields,
                        service_owner: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  验证任务
                  <input
                    required
                    value={fields.verification_task}
                    onChange={(event) =>
                      setFields({
                        ...fields,
                        verification_task: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  恢复条件
                  <textarea
                    required
                    rows={3}
                    value={fields.recovery_condition}
                    onChange={(event) =>
                      setFields({
                        ...fields,
                        recovery_condition: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  轮换依据
                  <textarea
                    required
                    rows={2}
                    value={fields.reason}
                    onChange={(event) =>
                      setFields({ ...fields, reason: event.target.value })
                    }
                  />
                </label>
                <div className="form-actions">
                  <button
                    className="button primary"
                    type="submit"
                    disabled={rotate.isPending}
                  >
                    发起轮换
                  </button>
                </div>
              </form>
              {rotate.isError && <ErrorPanel error={rotate.error} />}
            </Panel>
          </aside>
        </div>
      )}
    </section>
  );
}

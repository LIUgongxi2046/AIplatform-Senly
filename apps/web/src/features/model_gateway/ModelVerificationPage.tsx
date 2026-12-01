import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ModelVerificationReviewDecision } from "@senly/contracts/capabilities";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import { Facts, Panel, Pill, StatusPanel } from "../../components/screen";
import { getRun } from "../runtime/api";
import { stateLabel } from "../runtime/common";
import {
  listVerifications,
  listVerificationProfiles,
  readVerificationReview,
  startVerification,
  submitVerificationReview,
} from "./api";
import { formatTime, statusNames, verificationNames } from "./labels";
import {
  MissingModel,
  ModelState,
  useModel,
  useModelId,
  type Props,
} from "./management-shared";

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
  const selectedReview = verifications.data?.find(
    (item) => item.verification_id === reviewId,
  );
  const review = useQuery({
    queryKey: resourceKey(context, "model-verification-review", {
      modelId,
      reviewId,
    }),
    enabled: modelId !== null && selectedReview !== undefined,
    queryFn: async ({ signal }) => {
      if (!modelId || !selectedReview) throw new Error("请选择验证记录");
      const value = await readVerificationReview(
        api,
        modelId,
        selectedReview.verification_id,
        signal,
      );
      if (
        value.environment_id !== context.environment_id ||
        value.organization_id !== context.organization_id ||
        value.model_id !== modelId ||
        value.verification_id !== selectedReview.verification_id ||
        value.run_id !== selectedReview.run_id ||
        value.revision !== selectedReview.revision
      )
        throw new Error("复核记录与当前验证范围不一致");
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
      if (!modelId || !model.data || !selectedReview)
        throw new Error("请选择验证记录");
      if (!reviewReason.trim()) throw new Error("请填写处理依据");
      if (reviewDecision === "CONFIRM" && !reviewConfirmed)
        throw new Error("请先完成核对");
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
      )
        throw new Error("复核回执与当前验证范围不一致");
      return value;
    },
    onSuccess: async () => {
      setReviewKey(crypto.randomUUID());
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model", { id: modelId }),
      });
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model-verification-review", {
          modelId,
          reviewId,
        }),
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
                {profiles.isLoading && <StatusPanel state="loading" />}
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
                      <option
                        key={item.verification_id}
                        value={item.verification_id}
                      >
                        {item.verification_id} ·{" "}
                        {verificationNames[item.status]}
                      </option>
                    ))}
                  </select>
                </label>
                {reviewId && verifications.isSuccess && !selectedReview && (
                  <p role="status">当前模型范围内无法读取所选验证记录。</p>
                )}
                {review.isLoading && selectedReview && (
                  <StatusPanel state="loading" />
                )}
                {review.isError &&
                  !(
                    review.error instanceof ApiError &&
                    review.error.status === 404
                  ) && <ErrorPanel error={review.error} />}
                {review.isError &&
                  review.error instanceof ApiError &&
                  review.error.status === 404 && (
                    <p>当前验证没有人工复核记录。</p>
                  )}
                {review.data && (
                  <Facts
                    fields={{
                      处理决定: review.data.decision,
                      处理依据: review.data.reason,
                      复核员工: review.data.actor_id,
                      记录时间: formatTime(review.data.created_at),
                    }}
                  />
                )}
                <label className="field">
                  处理决定
                  <select
                    value={reviewDecision}
                    onChange={(event) => {
                      setReviewDecision(
                        event.target.value as ModelVerificationReviewDecision,
                      );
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
              {submitReview.isError && (
                <ErrorPanel error={submitReview.error} />
              )}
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
                    <tr>
                      <th>核查项</th>
                      <th>记录</th>
                      <th>状态</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>版本绑定</td>
                      <td>
                        {model.data.model_id} / {model.data.revision}
                      </td>
                      <td>{statusNames[model.data.status]}</td>
                    </tr>
                    <tr>
                      <td>凭证范围</td>
                      <td>
                        {model.data.definition.credential_ref} /{" "}
                        {model.data.definition.region}
                      </td>
                      <td>按当前权限核查</td>
                    </tr>
                    <tr>
                      <td>预算与计量</td>
                      <td>{model.data.definition.pricing_version}</td>
                      <td>按原调用记录读取</td>
                    </tr>
                    <tr>
                      <td>启用条件</td>
                      <td>{verificationNames[model.data.verification_state]}</td>
                      <td>启用需要独立决定</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div className="form-actions">
                <Link
                  className="button"
                  to={`/M04?model=${encodeURIComponent(modelId)}`}
                >
                  查看完整服务详情
                </Link>
                <Link className="button" to="/M01">
                  切换服务
                </Link>
                <Link className="button" to="/J04">
                  查看评估证据
                </Link>
              </div>
            </Panel>
          </div>
        </div>
      )}
    </section>
  );
}

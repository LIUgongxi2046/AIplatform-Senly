import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ModelCreateInput } from "@senly/contracts/capabilities";
import { ErrorPanel } from "../../components/States";
import { Panel, Pill, StatusPanel } from "../../components/screen";
import { createModel, updateModel } from "./api";
import {
  ModelState,
  useModel,
  useModelId,
  type Props,
} from "./management-shared";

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

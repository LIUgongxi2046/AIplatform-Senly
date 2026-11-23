import { useEffect, useRef } from "react";
import type { FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import type { ModelView } from "@senly/contracts/capabilities";
import type {
  ApplicationInferencePolicy,
  ApplicationView,
  CatalogDependencies,
} from "@senly/contracts/catalog";
import { markUnsaved } from "../../app/unsaved";
import { ErrorPanel } from "../../components/States";
import { ApiError, type ApiClient } from "../../lib/api";
import { updateApplication } from "./api";

type Binding = CatalogDependencies[number];

function modelKey(binding: Binding) {
  return `${binding.resource_id}@${binding.version}`;
}

function modelChoices(
  models: ModelView[],
  policy?: ApplicationInferencePolicy | null,
) {
  const choices = new Map<string, { binding: Binding; label: string }>();
  for (const model of models) {
    const binding = { resource_id: model.model_id, version: model.revision };
    choices.set(modelKey(binding), {
      binding,
      label: `${model.name} · ${model.definition.model_version} · r${model.revision}`,
    });
  }
  for (const binding of policy
    ? [policy.primary_model, policy.standby_model]
    : []) {
    const model = models.find((item) => item.model_id === binding.resource_id);
    if (model && !choices.has(modelKey(binding))) {
      choices.set(modelKey(binding), {
        binding,
        label: `${model.name} · r${binding.version}`,
      });
    }
  }
  return choices;
}

export function InferencePolicyForm({
  api,
  application,
  models,
  editable,
  saved,
  reload,
}: {
  api: ApiClient;
  application: ApplicationView;
  models: ModelView[];
  editable: boolean;
  saved: (application: ApplicationView) => Promise<void>;
  reload: () => Promise<void>;
}) {
  const policy = application.definition.inference_policy;
  const choices = modelChoices(models, policy);
  const formId = `D02:${application.application_id}`;
  const command = useRef<{ signature: string; id: string }>(null);
  useEffect(() => () => markUnsaved(formId, false), [formId]);
  const mutation = useMutation({
    mutationFn: (configuration: ApplicationInferencePolicy) => {
      const { primary_model, standby_model } = configuration;
      const bindings = new Map(
        application.definition.dependency_versions.map((item) => [
          item.resource_id,
          item,
        ]),
      );
      bindings.set(standby_model.resource_id, standby_model);
      const dependency_versions: CatalogDependencies = [primary_model];
      for (const binding of bindings.values()) {
        if (binding.resource_id !== primary_model.resource_id)
          dependency_versions.push(binding);
      }
      const definition = {
        ...application.definition,
        inference_policy: configuration,
        dependency_versions,
      };
      const signature = JSON.stringify({
        revision: application.version,
        definition,
      });
      if (command.current?.signature !== signature) {
        command.current = { signature, id: crypto.randomUUID() };
      }
      return updateApplication(
        api,
        application,
        { definition },
        command.current.id,
        new AbortController().signal,
      );
    },
    onSuccess: async (result) => {
      markUnsaved(formId, false);
      await saved(result);
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editable || mutation.isPending) return;
    const fields = new FormData(event.currentTarget);
    const primary = choices.get(String(fields.get("primary_model")))?.binding;
    const standby = choices.get(String(fields.get("standby_model")))?.binding;
    if (!primary || !standby)
      throw new Error("请选择当前可读取的主模型和备用模型版本");
    mutation.mutate({
      primary_model: primary,
      standby_model: standby,
      temperature: Number(fields.get("temperature")),
      max_output_tokens: Number(fields.get("max_output_tokens")),
      timeout_seconds: Number(fields.get("timeout_seconds")),
      max_cost_cny: Number(fields.get("max_cost_cny")).toFixed(2),
    });
  }

  const locked = !editable || mutation.isPending;
  const conflicted =
    mutation.error instanceof ApiError && mutation.error.status === 409;
  return (
    <form onSubmit={submit} onChange={() => markUnsaved(formId, true)}>
      {mutation.error && <ErrorPanel error={mutation.error} />}
      <div className="form-grid">
        {(
          [
            ["主模型", "primary_model"],
            ["备用模型", "standby_model"],
          ] as const
        ).map(([label, field]) => {
          const selected = policy?.[field];
          const key = selected ? modelKey(selected) : "";
          return (
            <label className="field" key={field}>
              <span>{label}</span>
              <select
                aria-label={label}
                name={field}
                defaultValue={choices.has(key) ? key : ""}
                disabled={locked}
                required
              >
                <option value="" disabled>
                  {selected && !choices.has(key)
                    ? "原模型当前不可读取"
                    : "选择登记模型版本"}
                </option>
                {[...choices].map(([value, option]) => (
                  <option key={value} value={value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          );
        })}
        <label className="field">
          <span>温度</span>
          <input
            name="temperature"
            type="number"
            min={0}
            max={2}
            step={0.1}
            defaultValue={policy?.temperature}
            disabled={locked}
            required
          />
        </label>
        <label className="field">
          <span>最大输出 Tokens</span>
          <input
            name="max_output_tokens"
            type="number"
            min={256}
            max={131072}
            defaultValue={policy?.max_output_tokens}
            disabled={locked}
            required
          />
        </label>
        <label className="field">
          <span>整体超时（秒）</span>
          <input
            name="timeout_seconds"
            type="number"
            min={1}
            max={600}
            defaultValue={policy?.timeout_seconds}
            disabled={locked}
            required
          />
        </label>
        <label className="field">
          <span>单次预算（元）</span>
          <input
            name="max_cost_cny"
            type="number"
            min={0.01}
            max={100}
            step={0.01}
            defaultValue={policy?.max_cost_cny}
            disabled={locked}
            required
          />
        </label>
      </div>
      <div className="form-actions">
        <button
          type="submit"
          className="button primary"
          disabled={locked || choices.size === 0 || conflicted}
        >
          {mutation.isPending ? "正在保存" : "保存项目草稿"}
        </button>
        {conflicted && (
          <button
            type="button"
            className="button"
            onClick={() => void reload()}
          >
            重新读取草稿
          </button>
        )}
      </div>
    </form>
  );
}

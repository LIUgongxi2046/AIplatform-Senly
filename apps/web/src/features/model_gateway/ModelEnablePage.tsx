import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { CapabilityEnableInput } from "@senly/contracts/capabilities";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import { Panel, StatusPanel } from "../../components/screen";
import { enableModel, listVerifications, updateModel } from "./api";
import {
  MissingModel,
  ModelState,
  useModel,
  useModelId,
  type Props,
} from "./management-shared";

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

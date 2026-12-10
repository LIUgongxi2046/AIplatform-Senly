import { useState } from "react";
import { Link } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ModelDisableInput } from "@senly/contracts/capabilities";
import { organizationName, resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import { Facts, Panel, Pill, StatusPanel } from "../../components/screen";
import { ConfirmationDialog } from "../../components/screen/ConfirmationDialog";
import {
  disableModel,
  exitModel,
  listModels,
  listRotations,
  recoverRotation,
  rotateCredential,
  verifyRotation,
  type CredentialRotation,
} from "./api";
import { formatTime, statusNames } from "./labels";
import {
  MissingModel,
  ModelState,
  useModel,
  useModelId,
  type Props,
} from "./management-shared";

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
            scope={organizationName(context)}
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

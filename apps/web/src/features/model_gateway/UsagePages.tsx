import { useState } from "react";
import { Link } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  BudgetApprovalInput,
  BudgetScopeInput,
  BudgetScopeView,
  ModelCallView,
} from "@senly/contracts/metering";
import type { ScreenProps } from "../../app/SenlyApplication";
import { organizationName, resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import {
  Facts,
  Metrics,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import {
  createBudgetScope,
  decideBudgetAdjustment,
  decideModelAccess,
  listBudgetAdjustments,
  listBudgetScopes,
  listCalls,
  listModelAccess,
  readCall,
  readUsageSummary,
  requestBudgetAdjustment,
  requestModelAccess,
  revokeModelAccess,
  type ModelAccessRecord,
} from "./api";
import { formatAmount, formatTime, isoRange, statusTone } from "./labels";

type Props = ScreenProps;

function rangeInputs(range: { since: string; until: string }): {
  from: string;
  to: string;
} {
  return { from: range.since.slice(0, 10), to: range.until.slice(0, 10) };
}

export function TokenCostPage({ api, context }: Props) {
  const [range, setRange] = useState(() => isoRange(7));
  const dates = rangeInputs(range);
  const summary = useQuery({
    queryKey: resourceKey(context, "usage-summary", dates),
    queryFn: ({ signal }) =>
      readUsageSummary(api, range.since, range.until, signal),
  });
  const calls = useQuery({
    queryKey: resourceKey(context, "usage-calls", { dates }),
    queryFn: ({ signal }) => listCalls(api, signal),
  });
  const confirmed = (summary.data?.items ?? []).reduce(
    (total, item) => total + Number(item.confirmed_amount),
    0,
  );
  const input = (summary.data?.items ?? []).reduce(
    (total, item) => total + Number(item.input_tokens),
    0,
  );
  const output = (summary.data?.items ?? []).reduce(
    (total, item) => total + Number(item.output_tokens),
    0,
  );
  const unknown = (summary.data?.items ?? []).reduce(
    (total, item) => total + item.unknown_calls,
    0,
  );
  return (
    <section className="cap4-page" aria-label="Token与成本">
      <div className="query-bar">
        <label>
          开始日期
          <input
            type="date"
            value={dates.from}
            onChange={(event) =>
              setRange({
                ...range,
                since: new Date(
                  `${event.target.value}T00:00:00Z`,
                ).toISOString(),
              })
            }
          />
        </label>
        <label>
          结束日期
          <input
            type="date"
            value={dates.to}
            onChange={(event) =>
              setRange({
                ...range,
                until: new Date(
                  `${event.target.value}T23:59:59Z`,
                ).toISOString(),
              })
            }
          />
        </label>
        <span className="caption">
          更新于 {summary.data ? formatTime(summary.data.as_of) : "读取中"}
        </span>
      </div>
      <Metrics
        items={[
          {
            label: "确认费用",
            value: `CNY ${confirmed.toFixed(2)}`,
            icon: "coins",
          },
          { label: "输入 Token", value: String(input), icon: "arrow-up" },
          { label: "输出 Token", value: String(output), icon: "zap" },
          { label: "待核对调用", value: String(unknown), icon: "clock" },
        ]}
      />
      {summary.isPending && <StatusPanel state="loading" />}
      {summary.isError && <ErrorPanel error={summary.error} />}
      <Panel title="应用费用明细">
        {summary.data && summary.data.items.length === 0 && (
          <div className="cap4-empty">当前范围与期限没有计量记录。</div>
        )}
        {summary.data && summary.data.items.length > 0 && (
          <div className="table-wrap">
            <table className="cap4-table">
              <thead>
                <tr>
                  <th scope="col">应用</th>
                  <th scope="col">输入 Token</th>
                  <th scope="col">输出 Token</th>
                  <th scope="col">缓存读取（输入内）</th>
                  <th scope="col">确认费用</th>
                  <th scope="col">未结预占</th>
                  <th scope="col">待核对</th>
                </tr>
              </thead>
              <tbody>
                {summary.data.items.map((item) => (
                  <tr key={item.application_id}>
                    <td>
                      <code>{item.application_id}</code>
                      <small>{item.calls} 次调用</small>
                    </td>
                    <td>{item.input_tokens}</td>
                    <td>{item.output_tokens}</td>
                    <td>{item.cache_read_tokens}</td>
                    <td>
                      {formatAmount(item.confirmed_amount, item.currency)}
                    </td>
                    <td>{formatAmount(item.reserved_amount, item.currency)}</td>
                    <td>{item.unknown_calls + item.pending_calls}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      <Panel title="调用记录">
        {calls.isPending && <StatusPanel state="loading" />}
        {calls.isError && <ErrorPanel error={calls.error} />}
        {calls.data && calls.data.items.length === 0 && (
          <div className="cap4-empty">当前范围还没有模型调用。</div>
        )}
        {calls.data && calls.data.items.length > 0 && (
          <div className="table-wrap">
            <table className="cap4-table">
              <thead>
                <tr>
                  <th scope="col">调用</th>
                  <th scope="col">应用</th>
                  <th scope="col">模型 / 版本</th>
                  <th scope="col">计价版本</th>
                  <th scope="col">发送 / 用量</th>
                  <th scope="col">确认费用</th>
                </tr>
              </thead>
              <tbody>
                {calls.data.items.map((item) => (
                  <tr key={item.call_id}>
                    <td>
                      <Link
                        className="text-button"
                        to={`/U04?call=${encodeURIComponent(item.call_id)}`}
                      >
                        {item.call_id}
                      </Link>
                      <small>{formatTime(item.created_at)}</small>
                    </td>
                    <td>
                      <code>{item.application_id}</code>
                    </td>
                    <td>
                      {item.configuration.model_version}
                      <small>{item.configuration.provider}</small>
                    </td>
                    <td>
                      <code>{item.configuration.pricing_version}</code>
                    </td>
                    <td>
                      {item.send_state} / {item.usage_state}
                    </td>
                    <td>
                      {item.actual_amount
                        ? formatAmount(item.actual_amount, item.currency)
                        : "待核对"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </section>
  );
}

export function UsageDetailPage({ api, context, params }: Props) {
  const callId = params.get("call");
  const call = useQuery({
    queryKey: resourceKey(context, "usage-call", { callId }),
    enabled: Boolean(callId),
    queryFn: async ({ signal }) => {
      if (!callId) throw new Error("请选择调用记录");
      const value = await readCall(api, callId, signal);
      if (
        value.call_id !== callId ||
        value.environment_id !== context.environment_id ||
        value.organization_id !== context.organization_id
      ) {
        throw new Error("调用记录与当前范围不一致");
      }
      return value;
    },
  });
  if (!callId) return <StatusPanel state="empty">请选择调用记录</StatusPanel>;
  return (
    <section className="cap4-page" aria-label="调用计量详情">
      <button
        type="button"
        className="button"
        onClick={() => void call.refetch()}
        disabled={call.isFetching}
      >
        刷新调用
      </button>
      {call.isFetching && <StatusPanel state="loading" />}
      {call.isError && <ErrorPanel error={call.error} />}
      {!call.isFetching && !call.isError && call.data && (
        <CallDetail call={call.data} organization={organizationName(context)} />
      )}
    </section>
  );
}

function CallDetail({ call, organization }: { call: ModelCallView; organization: string }) {
  const usageState = call.usage_state;
  return (
    <>
      <div className="state-strip">
        <code>{call.call_id}</code>
        <Pill value={call.send_state} />
        <Pill value={call.usage_state} />
        <span>
          {call.configuration.provider} · {call.configuration.model_version}
        </span>
      </div>
      <div className="grid-two section-space usage-detail-grid">
        <Panel title={call.call_id}>
          <Facts
            fields={{
              关联任务: call.run_id,
              步骤: call.step_id,
              应用: call.application_id,
              "固定 manifest": call.execution_manifest_id,
              发起主体: call.attribution.initiator_id,
              执行主体: call.attribution.executor_id,
              发生时组织: organization,
              成本中心: call.attribution.cost_center_id ?? "未登记",
              模型版本: call.configuration.model_version,
              配置版本: call.configuration.model_revision,
              计价版本: call.configuration.pricing_version,
              币种: call.currency,
              确认费用:
                call.actual_amount === null ? "待核对" : call.actual_amount,
              发送状态: call.send_state,
            }}
          />
          <h3>预算预占</h3>
          {call.reservations.map((reservation) => (
            <div className="cap4-note" key={reservation.scope_id}>
              <div>
                <strong>{reservation.scope_id}</strong>
                <p>
                  {formatAmount(reservation.amount, reservation.currency)} ·{" "}
                  {reservation.status} · 版本 {reservation.version}
                </p>
              </div>
              <Pill value={reservation.status} />
            </div>
          ))}
        </Panel>
        <Panel title="原生用量">
          <dl className="facts">
            {call.native_usage.map((entry) => (
              <div key={entry.source_field}>
                <dt>{entry.source_field}</dt>
                <dd>
                  {entry.quantity ?? "未知"} {entry.native_unit} · {entry.state}{" "}
                  · {entry.category} · 包含于{" "}
                  {entry.included_in.map((item) => String(item)).join(" / ") ||
                    "—"}
                </dd>
              </div>
            ))}
          </dl>
          {call.native_usage.length === 0 && (
            <p>
              {usageState === "Unknown"
                ? "供应商未返回原生用量，费用保持待核对。"
                : "当前调用没有原生用量记录。"}
            </p>
          )}
          <p className="caption">
            费用以确认回执为准；已包含的用量分类不重复相加。
          </p>
          <div className="cap4-links">
            <Link to={`/U01`}>返回费用汇总</Link>
            <Link
              to={`/R02?${new URLSearchParams({ run: call.run_id, return: `/U04?call=${call.call_id}` })}`}
            >
              查看本次 Run
            </Link>
            <Link to="/U05">预算控制</Link>
          </div>
        </Panel>
      </div>
    </>
  );
}

export function BudgetConfigPage({ api, context }: Props) {
  const client = useQueryClient();
  const scopes = useQuery({
    queryKey: resourceKey(context, "budget-scopes"),
    queryFn: ({ signal }) => listBudgetScopes(api, signal),
  });
  const [selected, setSelected] = useState<BudgetScopeView | null>(null);
  const [createFields, setCreateFields] = useState({
    scope_kind: "COST_CENTER",
    subject_ref: "",
    requested_limit_amount: "2000",
    valid_from: "",
    valid_until: "",
    reason: "48 家门店库存异常扩围，追加审批、回执查询与人工复核费用。",
    evidence_ref: "",
  });
  const [adjustFields, setAdjustFields] = useState({
    requested_limit_amount: "2000",
    valid_from: "",
    valid_until: "",
    reason: "预算额度追加",
    evidence_ref: "",
  });
  const create = useMutation({
    mutationFn: async () => {
      const input: BudgetScopeInput = {
        parent_scope_id: null,
        scope_kind: createFields.scope_kind as BudgetScopeInput["scope_kind"],
        subject_ref: createFields.subject_ref,
        currency: "CNY",
        requested_limit_amount: createFields.requested_limit_amount,
        valid_from: new Date(createFields.valid_from).toISOString(),
        valid_until: new Date(createFields.valid_until).toISOString(),
        reason: createFields.reason,
        evidence_refs: [createFields.evidence_ref || crypto.randomUUID()],
      };
      return createBudgetScope(
        api,
        input,
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "budget-scopes"),
      });
    },
  });
  const adjust = useMutation({
    mutationFn: async () => {
      if (!selected) throw new Error("请选择预算范围");
      return requestBudgetAdjustment(
        api,
        selected.scope_id,
        {
          expected_version: selected.version,
          requested_limit_amount: adjustFields.requested_limit_amount,
          valid_from: new Date(adjustFields.valid_from).toISOString(),
          valid_until: new Date(adjustFields.valid_until).toISOString(),
          reason: adjustFields.reason,
          evidence_refs: [adjustFields.evidence_ref || crypto.randomUUID()],
        },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "budget-scopes"),
      });
    },
  });
  return (
    <section className="cap4-page" aria-label="预算配置">
      <Metrics
        items={[
          {
            label: "预算范围",
            value: String(scopes.data?.items.length ?? "—"),
          },
          {
            label: "已批准额度",
            value: `CNY ${(scopes.data?.items ?? []).reduce((total, item) => total + Number(item.limit_amount ?? 0), 0).toFixed(2)}`,
          },
          {
            label: "未结预占",
            value: `CNY ${(scopes.data?.items ?? []).reduce((total, item) => total + Number(item.reserved_amount), 0).toFixed(2)}`,
          },
          {
            label: "已结算",
            value: `CNY ${(scopes.data?.items ?? []).reduce((total, item) => total + Number(item.confirmed_amount), 0).toFixed(2)}`,
          },
        ]}
      />
      <div className="cap4-grid section-space">
        <section>
          <Panel title="预算范围">
            {scopes.isPending && <StatusPanel state="loading" />}
            {scopes.isError && <ErrorPanel error={scopes.error} />}
            {scopes.data && scopes.data.items.length === 0 && (
              <div className="cap4-empty">当前范围还没有预算。</div>
            )}
            {scopes.data && scopes.data.items.length > 0 && (
              <div className="table-wrap">
                <table className="cap4-table">
                  <thead>
                    <tr>
                      <th scope="col">预算范围</th>
                      <th scope="col">主体</th>
                      <th scope="col">状态</th>
                      <th scope="col">批准额度</th>
                      <th scope="col">预占</th>
                      <th scope="col">已结算</th>
                      <th scope="col">版本</th>
                      <th scope="col">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {scopes.data.items.map((item) => (
                      <tr key={item.scope_id}>
                        <td>
                          <code>{item.scope_id}</code>
                          <small>{item.scope_kind}</small>
                        </td>
                        <td>{item.subject_ref}</td>
                        <td>
                          <Pill value={item.state} />
                        </td>
                        <td>
                          {item.limit_amount
                            ? formatAmount(item.limit_amount, item.currency)
                            : "未批准"}
                        </td>
                        <td>
                          {formatAmount(item.reserved_amount, item.currency)}
                        </td>
                        <td>
                          {formatAmount(item.confirmed_amount, item.currency)}
                        </td>
                        <td>{item.version}</td>
                        <td>
                          <button
                            className="text-button"
                            type="button"
                            onClick={() => setSelected(item)}
                          >
                            调整额度
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
          {selected && (
            <Panel title={`预算调整申请 · ${selected.scope_id}`}>
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  adjust.mutate();
                }}
              >
                <label className="field">
                  申请新增额度（CNY）
                  <input
                    required
                    type="number"
                    min="0.01"
                    value={adjustFields.requested_limit_amount}
                    onChange={(event) =>
                      setAdjustFields({
                        ...adjustFields,
                        requested_limit_amount: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  生效时间
                  <input
                    required
                    type="datetime-local"
                    value={adjustFields.valid_from}
                    onChange={(event) =>
                      setAdjustFields({
                        ...adjustFields,
                        valid_from: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  结束时间
                  <input
                    required
                    type="datetime-local"
                    value={adjustFields.valid_until}
                    onChange={(event) =>
                      setAdjustFields({
                        ...adjustFields,
                        valid_until: event.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  预算依据
                  <textarea
                    required
                    rows={3}
                    value={adjustFields.reason}
                    onChange={(event) =>
                      setAdjustFields({
                        ...adjustFields,
                        reason: event.target.value,
                      })
                    }
                  />
                </label>
                <div className="form-actions">
                  <button
                    className="button primary"
                    type="submit"
                    disabled={adjust.isPending}
                  >
                    提交预算复核
                  </button>
                </div>
              </form>
              {adjust.isError && <ErrorPanel error={adjust.error} />}
              {adjust.isSuccess && (
                <p role="status">预算调整申请已保存为待审批。</p>
              )}
            </Panel>
          )}
        </section>
        <aside>
          <Panel title="新建预算">
            <form
              className="form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                create.mutate();
              }}
            >
              <label className="field">
                范围类型
                <select
                  value={createFields.scope_kind}
                  onChange={(event) =>
                    setCreateFields({
                      ...createFields,
                      scope_kind: event.target.value,
                    })
                  }
                >
                  {[
                    "ORGANIZATION",
                    "DEPARTMENT",
                    "COST_CENTER",
                    "EMPLOYEE",
                    "SERVICE",
                    "APPLICATION",
                    "RUN",
                  ].map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                成本中心 / 主体（UUID）
                <input
                  required
                  value={createFields.subject_ref}
                  onChange={(event) =>
                    setCreateFields({
                      ...createFields,
                      subject_ref: event.target.value,
                    })
                  }
                />
              </label>
              <label className="field">
                申请新增额度（CNY）
                <input
                  required
                  type="number"
                  min="0.01"
                  value={createFields.requested_limit_amount}
                  onChange={(event) =>
                    setCreateFields({
                      ...createFields,
                      requested_limit_amount: event.target.value,
                    })
                  }
                />
              </label>
              <label className="field">
                生效时间
                <input
                  required
                  type="datetime-local"
                  value={createFields.valid_from}
                  onChange={(event) =>
                    setCreateFields({
                      ...createFields,
                      valid_from: event.target.value,
                    })
                  }
                />
              </label>
              <label className="field">
                结束时间
                <input
                  required
                  type="datetime-local"
                  value={createFields.valid_until}
                  onChange={(event) =>
                    setCreateFields({
                      ...createFields,
                      valid_until: event.target.value,
                    })
                  }
                />
              </label>
              <label className="field">
                预算依据
                <textarea
                  required
                  rows={3}
                  value={createFields.reason}
                  onChange={(event) =>
                    setCreateFields({
                      ...createFields,
                      reason: event.target.value,
                    })
                  }
                />
              </label>
              <div className="form-actions">
                <button
                  className="button primary"
                  type="submit"
                  disabled={create.isPending}
                >
                  提交预算复核
                </button>
              </div>
            </form>
            {create.isError && <ErrorPanel error={create.error} />}
            {create.isSuccess && <p role="status">预算申请已保存为待审批。</p>}
          </Panel>
        </aside>
      </div>
    </section>
  );
}

export function BudgetDecisionPage({ api, context }: Props) {
  const client = useQueryClient();
  const adjustments = useQuery({
    queryKey: resourceKey(context, "budget-adjustments", { state: "Pending" }),
    queryFn: ({ signal }) => listBudgetAdjustments(api, signal, "Pending"),
  });
  const scopes = useQuery({
    queryKey: resourceKey(context, "budget-scopes"),
    queryFn: ({ signal }) => listBudgetScopes(api, signal),
  });
  const [selected, setSelected] = useState<string | null>(null);
  const [fields, setFields] = useState({ decision: "APPROVE", reason: "" });
  const adjustment = (adjustments.data?.items ?? []).find(
    (item) => item.adjustment_id === selected,
  );
  const scope = (scopes.data?.items ?? []).find(
    (item) => item.scope_id === adjustment?.scope_id,
  );
  const decide = useMutation({
    mutationFn: async () => {
      if (!adjustment) throw new Error("请选择预算申请");
      const input: BudgetApprovalInput = {
        expected_version: adjustment.version,
        expected_scope_version: adjustment.expected_scope_version,
        decision: fields.decision as "APPROVE" | "REJECT",
        reason: fields.reason,
        evidence_refs: [crypto.randomUUID()],
      };
      return decideBudgetAdjustment(
        api,
        adjustment.adjustment_id,
        input,
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "budget-adjustments", {
          state: "Pending",
        }),
      });
      await client.invalidateQueries({
        queryKey: resourceKey(context, "budget-scopes"),
      });
    },
  });
  return (
    <section className="cap4-page" aria-label="预算额度与后续执行">
      <div className="cap4-grid">
        <section>
          <Panel title="待处理预算申请">
            {adjustments.isPending && <StatusPanel state="loading" />}
            {adjustments.isError && <ErrorPanel error={adjustments.error} />}
            {adjustments.data && adjustments.data.items.length === 0 && (
              <div className="cap4-empty">当前没有待审批的预算调整。</div>
            )}
            {adjustments.data && adjustments.data.items.length > 0 && (
              <div className="table-wrap">
                <table className="cap4-table">
                  <thead>
                    <tr>
                      <th scope="col">申请</th>
                      <th scope="col">预算范围</th>
                      <th scope="col">申请额度</th>
                      <th scope="col">期限</th>
                      <th scope="col">状态</th>
                      <th scope="col">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {adjustments.data.items.map((item) => (
                      <tr key={item.adjustment_id}>
                        <td>
                          <code>{item.adjustment_id}</code>
                          <small>{formatTime(item.created_at)}</small>
                        </td>
                        <td>
                          <code>{item.scope_id}</code>
                        </td>
                        <td>
                          {formatAmount(
                            item.requested_limit_amount,
                            item.currency,
                          )}
                        </td>
                        <td>
                          {formatTime(item.valid_from)}
                          <small>至 {formatTime(item.valid_until)}</small>
                        </td>
                        <td>
                          <Pill value={item.state} />
                        </td>
                        <td>
                          <button
                            className="text-button"
                            type="button"
                            onClick={() => setSelected(item.adjustment_id)}
                          >
                            处理
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </section>
        <aside>
          {adjustment && (
            <Panel title="处理预算申请">
              <Facts
                fields={{
                  申请额度: formatAmount(
                    adjustment.requested_limit_amount,
                    adjustment.currency,
                  ),
                  申请依据: adjustment.reason,
                  当前批准额度: scope?.limit_amount ?? "未批准或尚未读取",
                  当前预占: scope?.reserved_amount ?? "—",
                  当前结算: scope?.confirmed_amount ?? "—",
                  申请版本: adjustment.version,
                  预算版本: adjustment.expected_scope_version,
                }}
              />
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  decide.mutate();
                }}
              >
                <label className="field">
                  处理决定
                  <select
                    value={fields.decision}
                    onChange={(event) =>
                      setFields({ ...fields, decision: event.target.value })
                    }
                  >
                    <option value="APPROVE">批准</option>
                    <option value="REJECT">拒绝</option>
                  </select>
                </label>
                <label className="field">
                  处理依据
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
                  <button
                    className="button primary"
                    type="submit"
                    disabled={decide.isPending}
                  >
                    提交决定
                  </button>
                  <Link className="button" to="/U05">
                    预算控制
                  </Link>
                </div>
              </form>
              {decide.isError && <ErrorPanel error={decide.error} />}
              {decide.isSuccess && <p role="status">预算决定已保存。</p>}
            </Panel>
          )}
        </aside>
      </div>
    </section>
  );
}

export function ModelAccessPage({ api, context, params }: Props) {
  const client = useQueryClient();
  const modelId = params.get("model") ?? "";
  const access = useQuery({
    queryKey: resourceKey(context, "model-access", { modelId }),
    queryFn: ({ signal }) =>
      listModelAccess(api, signal, modelId ? { model_id: modelId } : {}),
  });
  const [selected, setSelected] = useState<ModelAccessRecord | null>(null);
  const [requestFields, setRequestFields] = useState({
    model_id: modelId,
    model_revision: "1",
    consumer_kind: "APPLICATION",
    consumer_id: "",
    application_id: "",
    environment: "PRODUCTION",
    purpose: context.purpose ?? "",
    actions: "model.call",
    scope_ref: "",
    budget_scope_id: "",
    quota_policy_ref: "",
    valid_from: "",
    expires_at: "",
    reason: "",
  });
  const [decision, setDecision] = useState({ decision: "APPROVE", reason: "" });
  const [revokeReason, setRevokeReason] = useState("");
  const request = useMutation({
    mutationFn: async () =>
      requestModelAccess(
        api,
        {
          model_id: requestFields.model_id,
          model_revision: Number(requestFields.model_revision),
          consumer_kind: requestFields.consumer_kind as "APPLICATION",
          consumer_id: requestFields.consumer_id,
          application_id: requestFields.application_id,
          environment: requestFields.environment as "PRODUCTION",
          purpose: requestFields.purpose,
          actions: requestFields.actions.split(",").map((item) => item.trim()),
          scope_ref: requestFields.scope_ref,
          budget_scope_id: requestFields.budget_scope_id,
          quota_policy_ref: requestFields.quota_policy_ref,
          valid_from: new Date(requestFields.valid_from).toISOString(),
          expires_at: new Date(requestFields.expires_at).toISOString(),
          reason: requestFields.reason,
        },
        crypto.randomUUID(),
        new AbortController().signal,
      ),
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model-access", { modelId }),
      });
    },
  });
  const decide = useMutation({
    mutationFn: async () => {
      if (!selected) throw new Error("请选择授权记录");
      return decideModelAccess(
        api,
        selected.access_id,
        {
          expected_version: selected.version,
          decision: decision.decision as "APPROVE",
          reason: decision.reason,
        },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model-access", { modelId }),
      });
    },
  });
  const revoke = useMutation({
    mutationFn: async () => {
      if (!selected) throw new Error("请选择授权记录");
      return revokeModelAccess(
        api,
        selected.access_id,
        { expected_version: selected.version, reason: revokeReason },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "model-access", { modelId }),
      });
    },
  });
  return (
    <section className="cap4-page" aria-label="模型调用授权">
      <div className="cap4-grid">
        <section>
          <Panel title="授权记录">
            {access.isPending && <StatusPanel state="loading" />}
            {access.isError && <ErrorPanel error={access.error} />}
            {access.data && access.data.items.length === 0 && (
              <div className="cap4-empty">当前模型还没有调用授权申请。</div>
            )}
            {access.data && access.data.items.length > 0 && (
              <div className="table-wrap">
                <table className="cap4-table">
                  <thead>
                    <tr>
                      <th scope="col">授权资源 / 编号</th>
                      <th scope="col">项目 / 消费方</th>
                      <th scope="col">环境与范围</th>
                      <th scope="col">额度 / 有效期</th>
                      <th scope="col">状态</th>
                      <th scope="col">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {access.data.items.map((item) => (
                      <tr key={item.access_id}>
                        <td>
                          <code>{item.access_id}</code>
                          <small>{item.definition.model_id}</small>
                        </td>
                        <td>
                          {item.definition.consumer_kind}
                          <small>{item.definition.consumer_id}</small>
                        </td>
                        <td>
                          {item.definition.environment}
                          <small>{item.definition.purpose}</small>
                        </td>
                        <td>
                          {item.definition.actions.join(" / ")}
                          <small>
                            至 {formatTime(item.definition.expires_at)}
                          </small>
                        </td>
                        <td>
                          <span
                            className={`pill ${statusTone(item.status)}`.trim()}
                          >
                            {item.status}
                          </span>
                        </td>
                        <td>
                          <button
                            className="text-button"
                            type="button"
                            onClick={() => setSelected(item)}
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
          </Panel>
          {selected && (
            <Panel title={`处理授权 ${selected.access_id}`}>
              <Facts
                fields={{
                  申请版本: selected.version,
                  申请主体: selected.requested_by,
                  模型: selected.definition.model_id,
                  预算范围: selected.definition.budget_scope_id,
                  配额策略: selected.definition.quota_policy_ref,
                  申请依据: selected.definition.reason,
                }}
              />
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  decide.mutate();
                }}
              >
                <label className="field">
                  决定
                  <select
                    value={decision.decision}
                    onChange={(event) =>
                      setDecision({ ...decision, decision: event.target.value })
                    }
                  >
                    <option value="APPROVE">批准</option>
                    <option value="REJECT">拒绝</option>
                  </select>
                </label>
                <label className="field">
                  决定依据
                  <textarea
                    required
                    rows={2}
                    value={decision.reason}
                    onChange={(event) =>
                      setDecision({ ...decision, reason: event.target.value })
                    }
                  />
                </label>
                <div className="form-actions">
                  <button
                    className="button primary"
                    type="submit"
                    disabled={decide.isPending}
                  >
                    提交决定
                  </button>
                </div>
              </form>
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  revoke.mutate();
                }}
              >
                <label className="field">
                  收回依据
                  <textarea
                    required
                    rows={2}
                    value={revokeReason}
                    onChange={(event) => setRevokeReason(event.target.value)}
                  />
                </label>
                <div className="form-actions">
                  <button
                    className="button"
                    type="submit"
                    disabled={revoke.isPending}
                  >
                    收回授权
                  </button>
                </div>
              </form>
              {decide.isError && <ErrorPanel error={decide.error} />}
              {revoke.isError && <ErrorPanel error={revoke.error} />}
            </Panel>
          )}
        </section>
        <aside>
          <Panel title="申请访问授权">
            <form
              className="form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                request.mutate();
              }}
            >
              {(
                [
                  ["model_id", "模型（UUID）"],
                  ["model_revision", "配置版本"],
                  ["consumer_id", "项目 / 消费方（UUID）"],
                  ["application_id", "应用（UUID）"],
                  ["purpose", "用途"],
                  ["actions", "动作（逗号分隔）"],
                  ["scope_ref", "范围（UUID）"],
                  ["budget_scope_id", "预算范围（UUID）"],
                  ["quota_policy_ref", "配额策略（UUID）"],
                ] as const
              ).map(([name, label]) => (
                <label className="field" key={name}>
                  {label}
                  <input
                    required
                    value={requestFields[name]}
                    onChange={(event) =>
                      setRequestFields({
                        ...requestFields,
                        [name]: event.target.value,
                      })
                    }
                  />
                </label>
              ))}
              <label className="field">
                环境
                <select
                  value={requestFields.environment}
                  onChange={(event) =>
                    setRequestFields({
                      ...requestFields,
                      environment: event.target.value,
                    })
                  }
                >
                  <option value="DEVELOPMENT">开发环境</option>
                  <option value="TEST">测试环境</option>
                  <option value="PRODUCTION">生产环境</option>
                </select>
              </label>
              <label className="field">
                生效时间
                <input
                  required
                  type="datetime-local"
                  value={requestFields.valid_from}
                  onChange={(event) =>
                    setRequestFields({
                      ...requestFields,
                      valid_from: event.target.value,
                    })
                  }
                />
              </label>
              <label className="field">
                到期时间
                <input
                  required
                  type="datetime-local"
                  value={requestFields.expires_at}
                  onChange={(event) =>
                    setRequestFields({
                      ...requestFields,
                      expires_at: event.target.value,
                    })
                  }
                />
              </label>
              <label className="field">
                申请依据
                <textarea
                  required
                  rows={2}
                  value={requestFields.reason}
                  onChange={(event) =>
                    setRequestFields({
                      ...requestFields,
                      reason: event.target.value,
                    })
                  }
                />
              </label>
              <div className="form-actions">
                <button
                  className="button primary"
                  type="submit"
                  disabled={request.isPending}
                >
                  申请访问授权
                </button>
              </div>
            </form>
            {request.isError && <ErrorPanel error={request.error} />}
            {request.isSuccess && <p role="status">授权申请已保存为待审批。</p>}
          </Panel>
        </aside>
      </div>
    </section>
  );
}

import { useState } from "react";
import { Decimal } from "decimal.js";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  ActionButton,
  ActionLink,
  EmptyState,
  Facts,
  Metrics,
  PageHead,
  Panel,
  RecordTable,
  SectionNav,
} from "../../components/screen";
import {
  listBudgetAdjustments,
  listBudgetScopes,
  listCalls,
  readCall,
  readModelUsageTotals,
  readUsageSummary,
  reconcileUsageCall,
} from "./api";
import { formatAmount, formatTime, isoRange } from "./labels";

const USAGE_SECTIONS = [
  { id: "U01", label: "Token与成本" },
  { id: "U02", label: "个人用量" },
  { id: "U03", label: "组织员工用量" },
  { id: "U04", label: "按次调用详情" },
  { id: "U05", label: "预算管理" },
  { id: "U06", label: "账单核对" },
  { id: "U07", label: "计量更正与复核" },
];
const Amount = Decimal.clone({ precision: 40 });

export function PersonalUsagePage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [range] = useState(() => isoRange(7));
  const callsQuery = useQuery({
    queryKey: resourceKey(context, "personal-usage-calls", range),
    queryFn: ({ signal }) => listCalls(api, signal, {mine: "true", ...range}),
  });
  const scopesQuery = useQuery({
    queryKey: resourceKey(context, "personal-budget-scopes"),
    queryFn: ({ signal }) => listBudgetScopes(api, signal),
  });

  const allCalls = callsQuery.data?.items ?? [];
  const personalCalls = allCalls.filter(
    (c) =>
      c.attribution.initiator_id === context.principal_id ||
      c.attribution.responsible_employee_id === context.principal_id,
  );
  const shown = personalCalls;
  const amounts = new Map<string, Decimal>();
  for (const item of shown) {
    if (item.actual_amount !== null) {
      amounts.set(item.currency, (amounts.get(item.currency) ?? new Amount(0)).plus(item.actual_amount));
    }
  }
  const confirmed = [...amounts].map(([currency, amount]) => formatAmount(amount.toFixed(), currency)).join(" · ");
  const unknownCount = shown.filter((item) => item.actual_amount === null).length;

  return (
    <>
      <PageHead
        title="个人用量"
        back={{ id: "U01", label: "Token与成本" }}
        actions={
          <ActionLink href="#U04" label="查看调用详情" kind="button" />
        }
      />
      <SectionNav items={USAGE_SECTIONS} currentId="U02" />

      {callsQuery.error && <ErrorPanel error={callsQuery.error} onRead={callsQuery.refetch} />}
      {callsQuery.isPending && <StatusPanel state="loading" title="正在读取本人调用记录" />}
      {callsQuery.isSuccess && <>
      <Metrics
        items={[
          { label: "统计窗口", value: `${range.since.slice(0, 10)} ~ ${range.until.slice(0, 10)}` },
          { label: "本人关联调用数", value: String(shown.length) },
          { label: "已核定金额", value: confirmed || "—" },
          { label: "未知待对账调用", value: String(unknownCount) },
        ]}
      />

      <Panel title="个人模型调用消耗明细（最近 50 次）">
        {shown.length > 0 ? (
          <RecordTable
            columns={[
              { header: "调用ID" },
              { header: "触发来源" },
              { header: "发送状态", pill: true },
              { header: "计量状态", pill: true },
              { header: "实际费用" },
            ]}
            rows={shown.map((item) => ({
              cells: [
                item.call_id,
                item.attribution.trigger_origin,
                item.send_state,
                item.usage_state,
                item.actual_amount === null
                  ? "未知/待对账"
                  : formatAmount(item.actual_amount, item.currency),
              ],
              target: `/U04?call=${encodeURIComponent(item.call_id)}`,
            }))}
            target="U04"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="暂无个人调用记录"
            description="在当前组织范围内暂未产生个人模型计量事件。"
            onClear={() => callsQuery.refetch()}
          />
        )}
      </Panel>

      </>}
      {scopesQuery.error && <ErrorPanel error={scopesQuery.error} onRead={scopesQuery.refetch} />}
      {scopesQuery.data ? (
        <Panel title="相关预算范围">
          <Facts
            fields={{
              已配置预算维度数: String(scopesQuery.data.items.length),
            }}
          />
        </Panel>
      ) : null}
    </>
  );
}

export function OrganizationUsagePage({ context, api }: ScreenProps) {
  const [range] = useState(() => isoRange(14));
  const summaryQuery = useQuery({
    queryKey: resourceKey(context, "org-usage-summary", range),
    queryFn: ({ signal }) => readUsageSummary(api, range.since, range.until, signal),
  });
  const modelTotalsQuery = useQuery({
    queryKey: resourceKey(context, "org-model-usage", range),
    queryFn: ({ signal }) => readModelUsageTotals(api, range.since, range.until, signal),
  });
  const callsQuery = useQuery({
    queryKey: resourceKey(context, "org-usage-calls"),
    queryFn: ({ signal }) => listCalls(api, signal),
  });

  const appItems = summaryQuery.data?.items ?? [];
  const modelItems = modelTotalsQuery.data ?? [];
  const calls = callsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="组织员工用量"
        back={{ id: "U01", label: "Token与成本" }}
        actions={
          <ActionLink href="#U06" label="前往账单核对" kind="button primary" />
        }
      />
      <SectionNav items={USAGE_SECTIONS} currentId="U03" />

      {summaryQuery.error ? <ErrorPanel error={summaryQuery.error} /> : null}
      {modelTotalsQuery.error ? <ErrorPanel error={modelTotalsQuery.error} /> : null}

      <Panel title="按应用消耗汇总">
        {appItems.length > 0 ? (
          <RecordTable
            columns={[
              { header: "应用ID" },
              { header: "调用次数" },
              { header: "输入 Token" },
              { header: "输出 Token" },
              { header: "确认费用" },
              { header: "未知调用数" },
            ]}
            rows={appItems.map((item) => ({
              cells: [
                item.application_id,
                item.calls,
                item.input_tokens,
                item.output_tokens,
                `${item.currency} ${item.confirmed_amount}`,
                item.unknown_calls,
              ],
            }))}
            target="U03"
          />
        ) : (
          <p className="caption">暂无应用汇总记录。</p>
        )}
      </Panel>

      <Panel title="按模型消耗分布">
        {modelItems.length > 0 ? (
          <RecordTable
            columns={[
              { header: "模型ID" },
              { header: "调用数" },
              { header: "输入/输出 Token" },
              { header: "已核定费用" },
              { header: "未知待核" },
            ]}
            rows={modelItems.map((m) => ({
              cells: [
                m.model_id,
                m.calls,
                `${m.input_tokens} / ${m.output_tokens}`,
                `${m.currency} ${m.confirmed_amount}`,
                m.unknown_calls,
              ],
            }))}
            target="U03"
          />
        ) : (
          <p className="caption">暂无模型维度的统计汇总。当前采样调用记录数：{calls.length}</p>
        )}
      </Panel>
    </>
  );
}

export function BillReconciliationPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const callsQuery = useQuery({
    queryKey: resourceKey(context, "bill-reconcile-calls"),
    queryFn: ({ signal }) => listCalls(api, signal),
  });
  const adjustmentsQuery = useQuery({
    queryKey: resourceKey(context, "bill-budget-adjustments"),
    queryFn: ({ signal }) => listBudgetAdjustments(api, signal, "Pending"),
  });

  const calls = callsQuery.data?.items ?? [];
  const needRecon = calls.filter(
    (c) => c.usage_state === "Unknown" || c.usage_state === "Pending" || c.actual_amount === null,
  );

  return (
    <>
      <PageHead
        title="账单核对"
        back={{ id: "U01", label: "Token与成本" }}
        actions={
          <ActionLink href="#U07" label="计量更正与复核" kind="button primary" />
        }
      />
      <SectionNav items={USAGE_SECTIONS} currentId="U06" />

      {callsQuery.error ? <ErrorPanel error={callsQuery.error} /> : null}

      <Metrics
        items={[
          { label: "账单调用样本", value: String(calls.length) },
          { label: "未知/待对账调用", value: String(needRecon.length) },
          { label: "已核对成功调用", value: String(calls.length - needRecon.length) },
          { label: "待审预算调整单", value: adjustmentsQuery.data ? String(adjustmentsQuery.data.items.length) : "—" },
        ]}
      />

      {adjustmentsQuery.error && <ErrorPanel error={adjustmentsQuery.error} onRead={adjustmentsQuery.refetch} />}
      <Panel
        title="原始回执与对账明细"
        action={
          <ActionButton
            action="refresh-bills"
            label="刷新账单状态"
            onClick={() => callsQuery.refetch()}
          />
        }
      >
        {calls.length > 0 ? (
          <RecordTable
            columns={[
              { header: "调用ID" },
              { header: "发送状态", pill: true },
              { header: "计量状态", pill: true },
              { header: "实际费用" },
              { header: "价格版本/源" },
            ]}
            rows={calls.map((c) => ({
              cells: [
                c.call_id,
                c.send_state,
                c.usage_state,
                c.actual_amount === null ? "未知/待对账" : formatAmount(c.actual_amount, c.currency),
                c.cost_source_ref ?? "-",
              ],
              target: `/U07?call=${encodeURIComponent(c.call_id)}`,
            }))}
            target="U07"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="暂无对账调用记录"
            description="等待真实模型调用事件生成后进行账单核对。"
            onClear={() => callsQuery.refetch()}
          />
        )}
      </Panel>
    </>
  );
}

export function MeteringCorrectionPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const callParam = params.get("call");

  const callsQuery = useQuery({
    queryKey: resourceKey(context, "correction-calls-selector"),
    queryFn: ({ signal }) => listCalls(api, signal),
  });
  const selectedCallId = callParam || callsQuery.data?.items[0]?.call_id || null;

  const callDetailQuery = useQuery({
    queryKey: resourceKey(context, "correction-call-detail", selectedCallId),
    enabled: Boolean(selectedCallId),
    queryFn: ({ signal }) => readCall(api, selectedCallId!, signal),
  });

  const reconcileMutation = useMutation({
    mutationFn: () =>
      reconcileUsageCall(
        api,
        callDetailQuery.data!.call_id,
        callDetailQuery.data!.version,
        `reconcile-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
    onSuccess: () => callDetailQuery.refetch(),
  });

  const call = callDetailQuery.data;

  return (
    <>
      <PageHead
        title="计量更正与复核"
        back={{ id: "U06", label: "账单核对" }}
      />
      <SectionNav items={USAGE_SECTIONS} currentId="U07" />

      {callsQuery.data && callsQuery.data.items.length > 0 ? (
        <Panel title="选择需核查或补采回执的调用">
          <label className="field">
            <span>Call ID</span>
            <select
              value={selectedCallId ?? ""}
              onChange={(e) => navigate(`/U07?call=${encodeURIComponent(e.target.value)}`)}
            >
              {callsQuery.data.items.map((item) => (
                <option key={item.call_id} value={item.call_id}>
                  {item.call_id} · {item.usage_state} ·{" "}
                  {item.actual_amount === null ? "未知费用" : `${item.currency} ${item.actual_amount}`}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {callDetailQuery.error ? <ErrorPanel error={callDetailQuery.error} /> : null}

      {call ? (
        <Panel
          title="调用原始用量与对账更正"
          action={
            <ActionButton
              action="reconcile-call"
              label={reconcileMutation.isPending ? "核查回执中..." : "按原调用号复核回执"}
              primary
              onClick={() => reconcileMutation.mutate()}
            />
          }
        >
          <Facts
            fields={{
              调用ID: call.call_id,
              关联运行: call.run_id,
              版本号: call.version,
              发送状态: call.send_state,
              计量状态: call.usage_state,
              实际核定费用:
                call.actual_amount === null
                  ? "未知/待对账（严禁填零）"
                  : formatAmount(call.actual_amount, call.currency),
              对账单引用: call.reconciliation_ref ?? "未绑定",
              更正记录数: String(call.correction_refs.length),
              结束时间: call.finished_at ? formatTime(call.finished_at) : "-",
            }}
          />
          {reconcileMutation.error ? <ErrorPanel error={reconcileMutation.error} /> : null}
          {call.native_usage.length > 0 ? (
            <RecordTable
              columns={[
                { header: "原生字段" },
                { header: "计量单位" },
                { header: "数量" },
                { header: "状态", pill: true },
                { header: "计费归类" },
              ]}
              rows={call.native_usage.map((entry) => ({
                cells: [
                  entry.source_field,
                  entry.native_unit,
                  entry.quantity ?? "未知",
                  entry.state,
                  entry.category,
                ],
              }))}
              target="U07"
            />
          ) : null}
        </Panel>
      ) : null}
    </>
  );
}

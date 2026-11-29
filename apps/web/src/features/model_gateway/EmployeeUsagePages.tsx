import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ModelCallView } from "@senly/contracts/metering";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  ActionLink,
  EmptyState,
  Facts,
  Metrics,
  PageHead,
  Panel,
  RecordTable,
  SectionNav,
  Toolbar,
} from "../../components/screen";
import { listAdoption } from "../adoption/api";
import { listIdentityMappings, listOrganizations } from "../identity/identity-api";
import { listRuns } from "../runtime/api";
import { listCalls, readUsageSummary } from "./api";
import { formatAmount, formatTime, isoRange } from "./labels";

const USAGE_SECTIONS = [
  { id: "U08", label: "员工使用排名" },
  { id: "U09", label: "员工使用详情" },
  { id: "U01", label: "Token与成本" },
  { id: "U04", label: "按次调用详情" },
];

type SortField = "calls" | "days" | "cost";

interface EmployeeUsageAggregate {
  principalId: string;
  displayName: string;
  employeeCode: string;
  departmentName: string;
  callCount: number;
  activeDays: number;
  knownAmount: number;
  unknownCostCount: number;
  sentCount: number;
  failedCount: number;
  currency: string;
}

function usageTimestamp(call: ModelCallView): string {
  return call.sent_at ?? call.created_at;
}

export function EmployeeUsageRankingPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [range, setRange] = useState(() => isoRange(14));
  const [searchText, setSearchText] = useState("");
  const [sortBy, setSortBy] = useState<SortField>("calls");

  const callsQuery = useQuery({
    queryKey: resourceKey(context, "gov-usage-ranking-calls"),
    queryFn: ({ signal }) => listCalls(api, signal),
  });
  const summaryQuery = useQuery({
    queryKey: resourceKey(context, "gov-usage-ranking-summary", range),
    queryFn: ({ signal }) => readUsageSummary(api, range.since, range.until, signal),
  });
  const mappingsQuery = useQuery({
    queryKey: resourceKey(context, "gov-usage-identities"),
    queryFn: ({ signal }) => listIdentityMappings(api, { limit: 100 }, signal),
  });
  const orgsQuery = useQuery({
    queryKey: resourceKey(context, "gov-usage-orgs"),
    queryFn: ({ signal }) => listOrganizations(api, { limit: 100 }, signal),
  });
  const adoptionQuery = useQuery({
    queryKey: resourceKey(context, "gov-usage-adoption"),
    queryFn: ({ signal }) => listAdoption(api, { limit: 50 }, signal),
  });

  const calls = callsQuery.data?.items ?? [];
  const mappings = mappingsQuery.data?.items ?? [];
  const orgMap = new Map(
    (orgsQuery.data?.items ?? []).map((org) => [org.resource_id, org.definition.name]),
  );
  const mappingByPrincipal = new Map(
    mappings.map((m) => [m.principal_id, m]),
  );

  const grouped = new Map<
    string,
    {
      days: Set<string>;
      calls: ModelCallView[];
      knownAmount: number;
      unknownCostCount: number;
      sentCount: number;
      failedCount: number;
      currency: string;
      orgId: string | null;
    }
  >();

  for (const call of calls) {
    const pid =
      call.attribution.responsible_employee_id ??
      call.attribution.initiator_employee_id ??
      call.attribution.initiator_id;
    const entry = grouped.get(pid) ?? {
      days: new Set<string>(),
      calls: [],
      knownAmount: 0,
      unknownCostCount: 0,
      sentCount: 0,
      failedCount: 0,
      currency: call.currency,
      orgId: call.attribution.department_id ?? call.attribution.owner_org_id,
    };
    entry.days.add(usageTimestamp(call).slice(0, 10));
    entry.calls.push(call);
    if (call.actual_amount === null) {
      entry.unknownCostCount += 1;
    } else {
      entry.knownAmount += Number(call.actual_amount);
    }
    if (call.send_state === "Sent") entry.sentCount += 1;
    if (call.error !== null) entry.failedCount += 1;
    grouped.set(pid, entry);
  }

  for (const m of mappings) {
    if (!grouped.has(m.principal_id)) {
      grouped.set(m.principal_id, {
        days: new Set<string>(),
        calls: [],
        knownAmount: 0,
        unknownCostCount: 0,
        sentCount: 0,
        failedCount: 0,
        currency: "CNY",
        orgId: m.definition.memberships[0]?.organization_id ?? m.organization_id,
      });
    }
  }

  const aggregates: EmployeeUsageAggregate[] = Array.from(grouped.entries()).map(
    ([principalId, entry]) => {
      const mapping = mappingByPrincipal.get(principalId);
      const orgId =
        entry.orgId ?? mapping?.definition.memberships[0]?.organization_id ?? null;
      return {
        principalId,
        displayName: mapping?.definition.display_name ?? `主体 ${principalId.slice(0, 8)}`,
        employeeCode: mapping?.definition.employee_id ?? principalId.slice(0, 8),
        departmentName:
          (orgId ? orgMap.get(orgId) : undefined) ?? "企业当前组织",
        callCount: entry.calls.length,
        activeDays: entry.days.size,
        knownAmount: entry.knownAmount,
        unknownCostCount: entry.unknownCostCount,
        sentCount: entry.sentCount,
        failedCount: entry.failedCount,
        currency: entry.currency,
      };
    },
  );

  const q = searchText.trim().toLowerCase();
  const filtered = aggregates
    .filter((row) => {
      if (!q) return true;
      return [row.displayName, row.employeeCode, row.departmentName, row.principalId]
        .join(" ")
        .toLowerCase()
        .includes(q);
    })
    .sort((a, b) => {
      if (sortBy === "days") return b.activeDays - a.activeDays || b.callCount - a.callCount;
      if (sortBy === "cost") return b.knownAmount - a.knownAmount || b.callCount - a.callCount;
      return b.callCount - a.callCount;
    });

  const activeUsersCount = aggregates.filter((a) => a.callCount > 0).length;
  const confirmedTotal = (summaryQuery.data?.items ?? []).reduce(
    (sum, item) => sum + Number(item.confirmed_amount),
    0,
  );
  const unknownCallsTotal = (summaryQuery.data?.items ?? []).reduce(
    (sum, item) => sum + item.unknown_calls,
    0,
  );

  const deptRollup = new Map<
    string,
    { members: Set<string>; calls: number; knownCost: number; unknownCalls: number }
  >();
  for (const row of filtered) {
    const cur = deptRollup.get(row.departmentName) ?? {
      members: new Set<string>(),
      calls: 0,
      knownCost: 0,
      unknownCalls: 0,
    };
    cur.members.add(row.principalId);
    cur.calls += row.callCount;
    cur.knownCost += row.knownAmount;
    cur.unknownCalls += row.unknownCostCount;
    deptRollup.set(row.departmentName, cur);
  }

  return (
    <>
      <PageHead
        title="员工使用排名"
        back={{ id: "H01", label: "工作台" }}
        actions={<ActionLink href="#U01" label="Token与成本口径" kind="button" />}
      />
      <SectionNav items={USAGE_SECTIONS} currentId="U08" />

      {callsQuery.error ? <ErrorPanel error={callsQuery.error} /> : null}
      {summaryQuery.error ? <ErrorPanel error={summaryQuery.error} /> : null}

      <Metrics
        items={[
          { label: "活跃员工", value: `${activeUsersCount} / ${aggregates.length}` },
          { label: "原始调用总数", value: String(calls.length) },
          { label: "已核定费用", value: `CNY ${confirmedTotal.toFixed(2)}` },
          { label: "未知待对账调用", value: String(unknownCallsTotal) },
        ]}
      />

      <Panel title="统计范围与排序">
        <div className="form-grid">
          <label className="field">
            <span>开始日期</span>
            <input
              type="date"
              value={range.since.slice(0, 10)}
              onChange={(e) =>
                setRange((prev) => ({
                  ...prev,
                  since: `${e.target.value}T00:00:00Z`,
                }))
              }
            />
          </label>
          <label className="field">
            <span>结束日期</span>
            <input
              type="date"
              value={range.until.slice(0, 10)}
              onChange={(e) =>
                setRange((prev) => ({
                  ...prev,
                  until: `${e.target.value}T23:59:59Z`,
                }))
              }
            />
          </label>
          <label className="field">
            <span>排序维度</span>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortField)}
            >
              <option value="calls">调用次数</option>
              <option value="days">活跃天数</option>
              <option value="cost">已确认费用</option>
            </select>
          </label>
        </div>
      </Panel>

      <Toolbar
        statuses={["全部"]}
        activeStatus="全部"
        onStatusChange={() => {}}
        query={searchText}
        onQueryChange={setSearchText}
        onExport={() => {
          void callsQuery.refetch();
          void summaryQuery.refetch();
        }}
        exportLabel="刷新排名"
        searchPlaceholder="搜索员工姓名、工号或部门"
      />

      <Panel title="员工排名">
        {filtered.length > 0 ? (
          <RecordTable
            columns={[
              { header: "排名" },
              { header: "员工" },
              { header: "部门与工号" },
              { header: "调用次数" },
              { header: "活跃天数" },
              { header: "已确认费用" },
              { header: "未知费用次数" },
            ]}
            rows={filtered.map((row, index) => ({
              cells: [
                String(index + 1),
                row.displayName,
                `${row.departmentName} · ${row.employeeCode}`,
                String(row.callCount),
                `${row.activeDays} 天`,
                row.knownAmount > 0 ? `${row.currency} ${row.knownAmount.toFixed(2)}` : "未知",
                String(row.unknownCostCount),
              ],
              target: `/U09?employee=${encodeURIComponent(row.principalId)}`,
            }))}
            target="U09"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="暂无员工调用记录"
            description="当前统计范围内没有关联的模型调用明细。"
            onClear={() => setSearchText("")}
          />
        )}
      </Panel>

      <Panel title="部门采用与费用汇总">
        <RecordTable
          columns={[
            { header: "组织 / 部门" },
            { header: "覆盖人数" },
            { header: "调用次数" },
            { header: "已确认费用" },
            { header: "未知费用数" },
          ]}
          rows={Array.from(deptRollup.entries()).map(([dept, stat]) => ({
            cells: [
              dept,
              `${stat.members.size} 人`,
              String(stat.calls),
              stat.knownCost > 0 ? `CNY ${stat.knownCost.toFixed(2)}` : "未知",
              String(stat.unknownCalls),
            ],
          }))}
          target="U08"
        />
        {(adoptionQuery.data?.items ?? []).length > 0 ? (
          <p className="caption">
            已关联采用队列 {adoptionQuery.data?.items.length ?? 0} 项。
          </p>
        ) : null}
      </Panel>
    </>
  );
}

export function EmployeeUsageDetailPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const employeeParam = params.get("employee");

  const callsQuery = useQuery({
    queryKey: resourceKey(context, "gov-emp-usage-calls"),
    queryFn: ({ signal }) => listCalls(api, signal),
  });
  const mappingsQuery = useQuery({
    queryKey: resourceKey(context, "gov-emp-usage-mappings"),
    queryFn: ({ signal }) => listIdentityMappings(api, { limit: 100 }, signal),
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "gov-emp-usage-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 50 }),
  });

  const allCalls = callsQuery.data?.items ?? [];
  const mappings = mappingsQuery.data?.items ?? [];
  const targetPrincipalId =
    employeeParam ||
    mappings[0]?.principal_id ||
    allCalls[0]?.attribution.responsible_employee_id ||
    allCalls[0]?.attribution.initiator_id ||
    context.principal_id;

  const mapping = mappings.find((m) => m.principal_id === targetPrincipalId) ?? null;
  const employeeCalls = allCalls.filter(
    (c) =>
      c.attribution.responsible_employee_id === targetPrincipalId ||
      c.attribution.initiator_employee_id === targetPrincipalId ||
      c.attribution.initiator_id === targetPrincipalId,
  );
  const runs = (runsQuery.data?.items ?? []).filter(
    (r) =>
      r.initiator_id === targetPrincipalId ||
      employeeCalls.some((c) => c.run_id === r.run_id),
  );

  const activeDays = new Set(employeeCalls.map((c) => usageTimestamp(c).slice(0, 10)));
  const knownAmount = employeeCalls.reduce(
    (sum, c) => sum + (c.actual_amount ? Number(c.actual_amount) : 0),
    0,
  );
  const unknownCostCount = employeeCalls.filter((c) => c.actual_amount === null).length;

  const byModel = new Map<
    string,
    { count: number; sent: number; failed: number; knownCost: number; unknown: number }
  >();
  for (const c of employeeCalls) {
    const key = `${c.configuration.provider} / ${c.configuration.model_id}`;
    const entry = byModel.get(key) ?? {
      count: 0,
      sent: 0,
      failed: 0,
      knownCost: 0,
      unknown: 0,
    };
    entry.count += 1;
    if (c.send_state === "Sent") entry.sent += 1;
    if (c.error !== null) entry.failed += 1;
    if (c.actual_amount === null) entry.unknown += 1;
    else entry.knownCost += Number(c.actual_amount);
    byModel.set(key, entry);
  }

  const byDay = new Map<string, { count: number; knownCost: number; unknown: number }>();
  for (const c of employeeCalls) {
    const day = usageTimestamp(c).slice(0, 10);
    const entry = byDay.get(day) ?? { count: 0, knownCost: 0, unknown: 0 };
    entry.count += 1;
    if (c.actual_amount === null) entry.unknown += 1;
    else entry.knownCost += Number(c.actual_amount);
    byDay.set(day, entry);
  }

  return (
    <>
      <PageHead
        title="员工使用详情"
        back={{ id: "U08", label: "员工使用排名" }}
        actions={<ActionLink href="#U04" label="查看原计量回执" kind="button" />}
      />
      <SectionNav items={USAGE_SECTIONS} currentId="U09" />

      {callsQuery.error && <ErrorPanel error={callsQuery.error} onRead={callsQuery.refetch} />}
      {mappingsQuery.error && <ErrorPanel error={mappingsQuery.error} onRead={mappingsQuery.refetch} />}
      {runsQuery.error && <ErrorPanel error={runsQuery.error} onRead={runsQuery.refetch} />}
      {(callsQuery.isPending || mappingsQuery.isPending) &&
        <StatusPanel state="loading" title="正在读取员工身份与用量" />}

      {callsQuery.isSuccess && (!mappingsQuery.isPending || !!employeeParam) && <>
      <Panel title="发生时身份与归属">
        <Facts
          fields={{
            员工姓名: mapping?.definition.display_name ?? `主体 ${targetPrincipalId.slice(0, 8)}`,
            工号: mapping?.definition.employee_id ?? "-",
            主体ID: targetPrincipalId,
            调用次数: String(employeeCalls.length),
            活跃天数: `${activeDays.size} 天`,
            已核定费用: knownAmount > 0 ? `CNY ${knownAmount.toFixed(2)}` : "未知",
            未知费用调用数: String(unknownCostCount),
          }}
        />
        {mappings.length > 0 ? (
          <label className="field">
            <span>切换查看员工</span>
            <select
              value={targetPrincipalId}
              onChange={(e) =>
                navigate(`/U09?employee=${encodeURIComponent(e.target.value)}`)
              }
            >
              {mappings.map((m) => (
                <option key={m.principal_id} value={m.principal_id}>
                  {m.definition.display_name} ({m.definition.employee_id})
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </Panel>

      <Panel title="模型与触发分布">
        {byModel.size > 0 ? (
          <RecordTable
            columns={[
              { header: "模型标识" },
              { header: "调用总数" },
              { header: "成功发送" },
              { header: "异常次数" },
              { header: "确认费用" },
              { header: "未知次数" },
            ]}
            rows={Array.from(byModel.entries()).map(([modelKey, stat]) => ({
              cells: [
                modelKey,
                String(stat.count),
                String(stat.sent),
                String(stat.failed),
                stat.knownCost > 0 ? `CNY ${stat.knownCost.toFixed(2)}` : "未知",
                String(stat.unknown),
              ],
            }))}
            target="U04"
          />
        ) : (
          <p className="caption">该员工当前周期无模型调用明细。</p>
        )}
      </Panel>

      <Panel title="每日使用明细">
        {byDay.size > 0 ? (
          <RecordTable
            columns={[
              { header: "日期 (UTC)" },
              { header: "调用次数" },
              { header: "已核定费用" },
              { header: "未知费用数" },
            ]}
            rows={Array.from(byDay.entries()).map(([day, stat]) => ({
              cells: [
                day,
                String(stat.count),
                stat.knownCost > 0 ? `CNY ${stat.knownCost.toFixed(2)}` : "未知",
                String(stat.unknown),
              ],
            }))}
            target="U09"
          />
        ) : (
          <p className="caption">暂无每日明细记录。</p>
        )}
      </Panel>

      <Panel title="原始调用与任务记录">
        {employeeCalls.length > 0 ? (
          <RecordTable
            columns={[
              { header: "调用ID" },
              { header: "触发来源" },
              { header: "计量状态", pill: true },
              { header: "实际费用" },
              { header: "发生时间" },
            ]}
            rows={employeeCalls.map((item) => ({
              cells: [
                item.call_id,
                item.attribution.trigger_origin,
                item.usage_state,
                item.actual_amount === null
                  ? "未知"
                  : formatAmount(item.actual_amount, item.currency),
                formatTime(usageTimestamp(item)),
              ],
              target: `/U04?call=${encodeURIComponent(item.call_id)}`,
            }))}
            target="U04"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">暂无关联原始调用回执。</p>
        )}
        {runsQuery.isPending && <StatusPanel state="loading" title="正在读取关联运行记录" />}
        {runs.length > 0 ? (
          <div className="actions">
            {runs.slice(0, 5).map((r) => (
              <Link
                key={r.run_id}
                className="text-button"
                to={`/R05?run=${encodeURIComponent(r.run_id)}`}
              >
                查看运行链路 {r.run_id.slice(0, 8)}
              </Link>
            ))}
          </div>
        ) : null}
      </Panel>
      </>}
    </>
  );
}

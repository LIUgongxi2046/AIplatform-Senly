import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type {
  HookDecision, HookDecisionRecord, HookMountPoint, HookPolicyDefinition,
} from "@senly/contracts/governance-upgrade-v1.8.0";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { useSectionHref } from "../../app/section-route";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { RunStream } from "../../lib/run-stream";
import { icon } from "../../shell/ShellChrome";
import { useHarnessList, useHarnessPatch } from "./data";
import { EmptyRow, Pill } from "./elements";
import {
  formatHookAst,
  formatReasonCode,
  HookPipelineView,
  MOUNT_POINT_META,
} from "./harness-visuals";

const decisions = ["ALL", "Deny", "Ask", "Allow"] as const;

export default function HooksPage(props: ScreenProps) {
  const href = useSectionHref();
  const client = useQueryClient();
  const patch = useHarnessPatch(props);
  const [point, setPoint] = useState<HookMountPoint>("InputAdmission");
  const [decision, setDecision] = useState<HookDecision | "ALL">("ALL");
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const run = props.params.get("run");
  const filters = new URLSearchParams();
  if (run) filters.set("run_id", run);
  if (decision !== "ALL") filters.set("decision", decision);
  const policies = useHarnessList<HookPolicyDefinition>(props, `hooks?mount_point=${point}`, "HookPolicyDefinition");
  const audit = useHarnessList<HookDecisionRecord>(props, `hooks/audit?${filters}`, "HookDecisionRecord",
    { key: "harness-hook-audit" });

  const { api, context } = props;
  useEffect(() => {
    if (!run || props.workbench === "employee") return;
    const seen = new Map<string, bigint>();
    const stream = new RunStream(api, context, run, null, (projection) => {
      if (!projection) return;
      let changed = false;
      for (const { pointer } of projection.resources.values()) {
        if (pointer.resource_type !== "audit") continue;
        const version = BigInt(pointer.version);
        if (version <= (seen.get(pointer.object_id) ?? 0n)) continue;
        seen.set(pointer.object_id, version);
        changed = true;
      }
      if (changed) void client.invalidateQueries({
        queryKey: resourceKey(context, "harness-hook-audit").slice(0, 6),
      });
    }, setError);
    void stream.start().catch((failure: unknown) => stream.fail(failure));
    return () => stream.dispose();
  }, [api, context, run, client, props.workbench]);

  async function toggle(rule: HookPolicyDefinition) {
    setPending(true);
    setError(null);
    try {
      const path = `hooks/${rule.policy_id}${rule.mandatory ? "/mandatory" : ""}`;
      await patch<HookPolicyDefinition>(path, {
        expected_version: rule.version, enabled: !rule.enabled,
      }, rule.version, "HookPolicyDefinition");
      await policies.refetch();
    } catch (failure) {
      setError(failure);
    } finally {
      setPending(false);
    }
  }

  if (props.workbench === "employee") return <StatusPanel state="denied" />;
  return <>
    <div className="panel">
      <div className="panel-head panel-pad"><h2>6 挂载点声明式 Hook 策略</h2></div>
      <div className="panel-pad">
        <HookPipelineView
          activePoint={point}
          onSelectPoint={setPoint}
          auditRecords={audit.data ?? []}
          activePolicyCount={policies.data?.length ?? 0}
        />
        <div className="gov-inline-list section-space">
          {policies.error && <ErrorPanel error={policies.error} onRead={policies.refetch} />}
          {policies.isPending && <StatusPanel state="loading" />}
          {policies.data?.length === 0 && <StatusPanel state="empty" />}
          {policies.data?.map(rule => <div className="gov-rule-row" key={rule.policy_id}>
            <div>
              <strong>{rule.code} · {rule.name}</strong>
              <div className="caption">优先级 {rule.priority} · 作用域 {rule.scope}</div>
              <div className="gov-rule-human">触发条件：{formatHookAst(rule.ast)}</div>
              <details><summary>技术条件（AST）</summary><code>{JSON.stringify(rule.ast)}</code></details>
            </div>
            <div className="actions">
              {rule.mandatory ? <span className="gov-lock-badge">{icon("lock-keyhole")}企业强制底线</span>
                : <span className="pill">{rule.scope === "ORG_POLICY" ? "组织策略" : "应用模板"}</span>}
              <Pill value={rule.decision} />
              <button type="button" className="button" disabled={pending || (rule.mandatory && props.workbench !== "governance")}
                onClick={() => void toggle(rule)}>{rule.enabled ? "已启用" : "已停用"}</button>
            </div>
          </div>)}
          {error !== null && <ErrorPanel error={error} />}
        </div>
      </div>
    </div>
    <div className="panel section-space">
      <div className="panel-head panel-pad">
        <h2>不可变拦截审计流水（HookDecisionRecord）</h2>
        <div className="actions">
          {decisions.map(item => <button type="button" key={item} className={`tab ${decision === item ? "active" : ""}`}
            aria-pressed={decision === item} onClick={() => setDecision(item)}>{item === "ALL" ? "全部" : item}</button>)}
        </div>
      </div>
      {audit.error && <ErrorPanel error={audit.error} onRead={audit.refetch} />}
      {audit.isPending && <StatusPanel state="loading" />}
      {audit.data && <div className="table-wrap"><table>
        <thead><tr><th>审计号</th><th>时间</th><th>Run / Step</th><th>挂载点</th><th>规则</th><th>裁决</th><th>原因说明</th></tr></thead>
        <tbody>
          {audit.data.length === 0 && <EmptyRow columns={7} />}
          {audit.data.map(entry => <tr key={entry.record_id}>
            <td title={entry.audit_event_id ?? entry.record_id}>
              {entry.audit_event_id ? `AUD-${entry.audit_event_id.slice(0, 8)}` : `REC-${entry.record_id.slice(0, 8)}`}
            </td>
            <td>{new Date(entry.recorded_at).toLocaleString()}</td>
            <td title={`${entry.run_id} / ${entry.step_id}`}>
              <a className="text-button" href={href(`#/J12?${new URLSearchParams({ run: entry.run_id })}`)}>
                任务 #{entry.run_id.slice(0, 8)} / 步骤 #{entry.step_id.slice(0, 8)}</a>
            </td>
            <td>{MOUNT_POINT_META[entry.mount_point].title} ({entry.mount_point})</td>
            <td title={entry.policy_id ?? ""}>
              {policies.data?.find(rule => rule.policy_id === entry.policy_id)?.name
                ?? (entry.policy_id ? `策略 #${entry.policy_id.slice(0, 8)}` : "—")}
            </td>
            <td><Pill value={entry.decision} /></td><td>{formatReasonCode(entry.reason_code)}</td>
          </tr>)}
        </tbody>
      </table></div>}
    </div>
  </>;
}

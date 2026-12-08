import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ActionProposal } from "@senly/contracts/governance-upgrade-v1.8.0";
import { Ajv2020 } from "ajv/dist/2020.js";
import { fullFormats } from "ajv-formats/dist/formats.js";
import upgradeSchema from "../../../../../design/lld/governance-upgrade-v1.8.0.schema.json";
import sharedSchema from "../../../../../design/lld/shared.schema.json";
import type { ScreenProps } from "../../app/SenlyApplication";
import { contextStore, resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { RunStream } from "../../lib/run-stream";
import { ontologyPath, ontologyValidator, readOntologyList } from "./governance-api";
import { GovernanceDialog, GovernanceEmpty } from "./governance-shared";

const validateProposal = ontologyValidator<ActionProposal>("ActionProposal");
const pendingStates = new Set(["ApprovalPending", "Unknown", "Failed"]);

interface VisibleBusinessField {
  field: string;
  label: string;
  value: string;
  unit: string | null;
}

interface ProposalBusinessSummary {
  action_code: string;
  action_label: string;
  approve_button_label: string;
  object_type_code: string | null;
  object_type_name: string | null;
  target_object_id: string;
  store_display: string | null;
  batch_display: string;
  scope_description: string;
  quantity: string | null;
  unit: string | null;
  visible_fields: VisibleBusinessField[];
  redacted_fields: string[];
  missing_fields: string[];
  expected_impact: string;
  object_access: "AVAILABLE" | "RESTRICTED" | "MISSING";
}

interface ProposalDetailResponse {
  proposal: ActionProposal;
  decision_reason: string | null;
  business_summary: ProposalBusinessSummary;
}

const proposalDetailAjv = new Ajv2020({ strict: false, schemas: [sharedSchema, upgradeSchema] });
for (const [name, format] of Object.entries(fullFormats)) proposalDetailAjv.addFormat(name, format);

const validateDetail = proposalDetailAjv.compile<ProposalDetailResponse>({
  type: "object",
  additionalProperties: false,
  required: ["proposal", "decision_reason", "business_summary"],
  properties: {
    proposal: { $ref: "urn:senly:lld:governance-upgrade:1.8.0#/$defs/ActionProposal" },
    decision_reason: { type: ["string", "null"] },
    business_summary: {
      type: "object",
      additionalProperties: false,
      required: [
        "action_code", "action_label", "approve_button_label",
        "object_type_code", "object_type_name", "target_object_id",
        "store_display", "batch_display", "scope_description",
        "quantity", "unit", "visible_fields", "redacted_fields",
        "missing_fields", "expected_impact", "object_access",
      ],
      properties: {
        action_code: { type: "string", minLength: 1 },
        action_label: { type: "string", minLength: 1 },
        approve_button_label: { type: "string", minLength: 1 },
        object_type_code: { type: ["string", "null"] },
        object_type_name: { type: ["string", "null"] },
        target_object_id: { type: "string", minLength: 1 },
        store_display: { type: ["string", "null"] },
        batch_display: { type: "string", minLength: 1 },
        scope_description: { type: "string", minLength: 1 },
        quantity: { type: ["string", "null"] },
        unit: { type: ["string", "null"] },
        visible_fields: {
          type: "array",
          items: {
            type: "object",
            additionalProperties: false,
            required: ["field", "label", "value", "unit"],
            properties: {
              field: { type: "string" },
              label: { type: "string" },
              value: { type: "string" },
              unit: { type: ["string", "null"] },
            },
          },
        },
        redacted_fields: { type: "array", items: { type: "string" } },
        missing_fields: { type: "array", items: { type: "string" } },
        expected_impact: { type: "string", minLength: 1 },
        object_access: { enum: ["AVAILABLE", "RESTRICTED", "MISSING"] },
      },
    },
  },
});

function stateLabel(state: ActionProposal["state"]): string {
  switch (state) {
    case "ApprovalPending": return "待审批";
    case "Approved":
    case "Dispatching": return "审核通过，等待源回执";
    case "Verified": return "执行完成";
    case "Unknown": return "等待源回执（结果未知）";
    case "Rejected": return "已退回";
    case "Failed": return "执行失败 / 版本失配";
    default: return state;
  }
}

export function useActionProposals({ api, context }: Pick<ScreenProps, "api" | "context">) {
  return useQuery({ queryKey: resourceKey(context, "ontology-proposals"), queryFn: ({ signal }) =>
    readOntologyList(api, "proposals", validateProposal, signal), });
}

export function ProposalTaskLinks(props: Pick<ScreenProps, "api" | "context">) {
  const proposals = useActionProposals(props);
  const pending = proposals.data?.filter((item) => pendingStates.has(item.state));
  if (!pending?.length) return null;
  return <section className="panel panel-pad" aria-label="待处置动作提案">
    <div className="panel-head"><h2>待处置动作提案</h2><span className="pill blue">{pending.length}</span></div>
    <ul>{pending.map((item) => <li key={item.proposal_id}>
      <Link to={`/N20?record=${encodeURIComponent(item.proposal_id)}&run=${encodeURIComponent(item.run_id)}`}>
        {item.action_type_ref} · {item.target_object_id} · {item.state}
      </Link>
    </li>)}</ul>
  </section>;
}

function ProposalUpdates({ api, context, runId }: Pick<ScreenProps, "api" | "context"> & { runId: string }) {
  const client = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    const versions = new Map<string, bigint>();
    const key = resourceKey(context, "ontology-proposals").slice(0, 6);
    const stream = new RunStream(api, context, runId, null, (projection) => {
      let changed = false;
      for (const { pointer } of projection?.resources.values() ?? []) {
        if (pointer.resource_type !== "action") continue;
        const version = BigInt(pointer.version);
        if (version <= (versions.get(pointer.object_id) ?? 0n)) continue;
        versions.set(pointer.object_id, version);
        changed = true;
      }
      if (changed) void client.invalidateQueries({ queryKey: key });
    }, setError);
    const unregister = contextStore.registerCleanup(() => stream.dispose());
    void stream.start().catch((failure: unknown) => stream.fail(failure));
    return () => { unregister(); stream.dispose(); };
  }, [api, client, context, runId]);
  return error ? <ErrorPanel error={error} /> : null;
}

export function ActionProposalsPage({ api, context, params }: ScreenProps) {
  const [selected, setSelected] = useState<string | null>(params.get("record"));
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const client = useQueryClient();
  const proposals = useActionProposals({ api, context });
  const current = proposals.data?.find((item) => item.proposal_id === selected) ??
    (selected === null ? proposals.data?.[0] : undefined);

  useEffect(() => {
    setRejecting(false);
    setReason("");
  }, [current?.proposal_id, context.organization_id, context.request_epoch]);

  const detail = useQuery({
    queryKey: resourceKey(context, "ontology-proposal-detail", [current?.proposal_id, current?.version]),
    enabled: Boolean(current),
    queryFn: async ({ signal }) => {
      if (!current) throw new Error("当前范围没有动作提案");
      return api.read(`${ontologyPath}/proposals/${current.proposal_id}`, validateDetail, signal);
    },
  });
  const refresh = () => client.invalidateQueries({ queryKey: resourceKey(context, "ontology-proposals").slice(0, 6) });
  const decide = useMutation({
    mutationFn: ({ proposal, decision, decisionReason }: {
      proposal: ActionProposal; decision: "Approved" | "Rejected"; decisionReason: string | null;
    }) => api.writeVersioned(`${ontologyPath}/proposals/${proposal.proposal_id}/decision`, {
      decision, reason: decisionReason, expected_version: proposal.version,
    }, crypto.randomUUID(), proposal.version, validateProposal, new AbortController().signal),
    onSuccess: () => { setRejecting(false); setReason(""); return refresh(); },
  });
  const queryAction = useMutation({ mutationFn: (proposal: ActionProposal) => api.writeVersioned(
    `${ontologyPath}/proposals/${proposal.proposal_id}/query-action`, {}, crypto.randomUUID(),
    proposal.version, validateProposal, new AbortController().signal,
  ), onSuccess: refresh });
  if (proposals.error) return <ErrorPanel error={proposals.error} />;
  if (!proposals.data) return <StatusPanel state="loading" />;

  const activeProposal = detail.data?.proposal ?? current;
  const summary = detail.data?.business_summary;
  const drift = activeProposal && activeProposal.staged_source_version !== activeProposal.current_source_version;
  const approveButtonLabel = summary?.approve_button_label ?? (
    activeProposal ? `批准执行 ${activeProposal.action_type_ref}` : "批准执行"
  );

  return <>
    {activeProposal && <ProposalUpdates api={api} context={context} runId={activeProposal.run_id} key={activeProposal.run_id} />}
    <div className="gov-split">
      <section className="panel">
        <div className="panel-head panel-pad" style={{ marginBottom: 0 }}>
          <h2>ActionProposal 暂存写回队列</h2><span className="pill blue">CP25 + CP03</span>
        </div>
        {!proposals.data.length && <GovernanceEmpty>当前审批范围没有动作提案。</GovernanceEmpty>}
        <div className="table-wrap"><table>
          <thead><tr><th>提案号</th><th>动作类型</th><th>目标对象</th><th>提案版本 / 当前版本</th><th>状态</th></tr></thead>
          <tbody>{proposals.data.map((item) => <tr key={item.proposal_id}>
            <td><button className="table-record" type="button" onClick={() => setSelected(item.proposal_id)}>{item.proposal_id}</button></td>
            <td><code>{item.action_type_ref}</code></td><td>{item.target_object_id}</td>
            <td>{item.staged_source_version} / {item.current_source_version}</td>
            <td><span className="pill blue">{item.state}</span></td>
          </tr>)}</tbody>
        </table></div>
      </section>
      {activeProposal && <aside className="panel panel-pad">
        <div className="panel-head"><h2>{activeProposal.proposal_id} 提案核验与执行</h2>
          <span className="pill blue">{activeProposal.state}</span></div>
        <p className="caption">执行进度：{stateLabel(activeProposal.state)}</p>

        {detail.isPending && <StatusPanel state="loading" />}
        {detail.isError && <div className="section-space">
          <p className="gov-callout-error" role="alert">业务后果读取失败，不推算数量、单位或库存结果。</p>
          <ErrorPanel error={detail.error} onRead={() => void detail.refetch()} />
        </div>}

        {summary && <section className="section-space" aria-label="业务后果说明">
          <dl className="facts">
            <div><dt>操作对象</dt><dd>
              {summary.object_type_name ?? "对象类型名称缺失"}
              {summary.object_type_code ? `（${summary.object_type_code}）` : ""}
              <br />门店：{summary.store_display ?? "缺失（保留对象标识）"}
              <br />批次：{summary.batch_display}
            </dd></div>
            <div><dt>拟执行动作</dt><dd>
              <strong>{summary.action_label}</strong>（<code>{summary.action_code}</code>）
              <br />{summary.scope_description}
              {summary.quantity !== null && summary.unit !== null &&
                <><br />数量与单位：{summary.quantity} {summary.unit}</>}
            </dd></div>
            <div><dt>预期影响</dt><dd>{summary.expected_impact}</dd></div>
          </dl>
          {summary.object_access === "RESTRICTED" && <p className="gov-callout-warn section-space">
            当前岗位权限受限，目标业务对象属性已隐藏。
          </p>}
          {summary.visible_fields.length > 0 && <dl className="facts section-space">
            {summary.visible_fields.map((item) => <div key={item.field}>
              <dt>{item.label}</dt>
              <dd>{item.value}{item.unit ? ` ${item.unit}` : ""}</dd>
            </div>)}
          </dl>}
          {summary.redacted_fields.length > 0 && <p className="caption section-space">
            受当前岗位字段权限限制已隐藏：{summary.redacted_fields.join("、")}
          </p>}
          {summary.missing_fields.length > 0 && <p className="caption section-space">
            以下业务信息当前缺失，请结合标识核对：{summary.missing_fields.join("、")}
          </p>}
        </section>}

        {drift && <div className="gov-callout-error section-space">
          源版本已更新（提案锁定版本 {activeProposal.staged_source_version}，当前最新 {activeProposal.current_source_version}），请核对变更后的对象版本，当前阻止批准。
        </div>}

        {activeProposal.state === "Verified" && <p className="gov-callout-warn section-space">
          已执行完成 · 源系统回执：{activeProposal.source_receipt_ref ?? "已确认"}
        </p>}
        {(activeProposal.state === "Approved" || activeProposal.state === "Dispatching") &&
          <p className="gov-callout-warn section-space">
            审核已通过，正在等待源系统回执。
          </p>}
        {activeProposal.state === "Unknown" && <p className="gov-callout-warn section-space">
          源系统回执未知，可通过只读“核查原单据”确认状态，不会重复写入。
        </p>}
        {detail.data?.decision_reason && <p className="section-space">退回原因：{detail.data.decision_reason}</p>}

        <div className="form-actions section-space">
          {activeProposal.state === "ApprovalPending" && <>
            <button className="button" type="button" onClick={() => setRejecting(true)}>退回提案</button>
            <button className="button primary" type="button"
              disabled={Boolean(drift) || decide.isPending || detail.isError}
              onClick={() => decide.mutate({ proposal: activeProposal, decision: "Approved", decisionReason: null })}>
              {approveButtonLabel}
            </button>
          </>}
          {activeProposal.state === "Unknown" && <button className="button primary" type="button"
            disabled={queryAction.isPending} onClick={() => queryAction.mutate(activeProposal)}>核查原单据</button>}
        </div>
        {decide.error && !rejecting && <ErrorPanel error={decide.error} operation="write" />}
        {queryAction.error && <ErrorPanel error={queryAction.error} />}

        <details className="section-space">
          <summary>技术详情（版本、参数摘要、JSON 与原始回执）</summary>
          <dl className="facts section-space">
            <div><dt>动作与目标标识</dt><dd>{activeProposal.action_type_ref} · {activeProposal.target_object_id}</dd></div>
            <div><dt>源对象版本校验</dt><dd>{activeProposal.staged_source_version} / {activeProposal.current_source_version}</dd></div>
            <div><dt>前置规则检查</dt><dd>{activeProposal.precheck_status}</dd></div>
            <div><dt>CP03 动作编号</dt><dd>{activeProposal.cp03_action_id ?? "未分配"}</dd></div>
            <div><dt>回执与追踪</dt><dd>{activeProposal.source_receipt_ref ?? "等待源回执"}</dd></div>
            <div><dt>参数摘要</dt><dd><code>{activeProposal.params_digest}</code></dd></div>
          </dl>
          <div className="section-space">
            <pre className="gov-code-pre">{JSON.stringify(activeProposal.parameters, null, 2)}</pre>
          </div>
        </details>
      </aside>}
      {selected && !activeProposal && <aside className="panel panel-pad"><h2>当前岗位无法查看此提案</h2></aside>}
    </div>
    {rejecting && activeProposal && <GovernanceDialog title="退回提案" onClose={() => setRejecting(false)}>
      <form onSubmit={(event) => {
        event.preventDefault();
        if (reason.trim()) decide.mutate({ proposal: activeProposal, decision: "Rejected", decisionReason: reason.trim() });
      }}>
        <label className="field"><span>退回原因</span><textarea maxLength={2000} required value={reason}
          onChange={(event) => setReason(event.target.value)} /></label>
        {decide.error && <ErrorPanel error={decide.error} operation="write" />}
        <div className="form-actions"><button className="button primary" disabled={!reason.trim() || decide.isPending}>确认退回</button></div>
      </form>
    </GovernanceDialog>}
  </>;
}

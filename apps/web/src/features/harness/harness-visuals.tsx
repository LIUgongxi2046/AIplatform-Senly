import { useState } from "react";
import type {
  HarnessProfileRevision,
  HookAstComparator,
  HookAstNode,
  HookAstScalar,
  HookDecisionRecord,
  HookMountPoint,
  HookPolicyDefinition,
  SandboxProfileDefinition,
  TrajectoryReplayDiff,
  TrajectoryStepObservation,
} from "@senly/contracts/governance-upgrade-v1.8.0";
import { Pill } from "./elements";

export const MOUNT_POINT_ORDER: HookMountPoint[] = [
  "InputAdmission",
  "BeforeModelSend",
  "PreToolUse",
  "BeforeLocalInput",
  "PostToolUse",
  "BeforeAdoption",
];

export const MOUNT_POINT_META: Readonly<
  Record<HookMountPoint, { step: number; title: string; desc: string }>
> = {
  InputAdmission: { step: 1, title: "输入准入", desc: "请求进入前的身份与意图校验" },
  BeforeModelSend: { step: 2, title: "模型发送前", desc: "提示词脱敏与上下文合规检查" },
  PreToolUse: { step: 3, title: "工具调用前", desc: "外部调用与写操作授权门禁" },
  BeforeLocalInput: { step: 4, title: "本地输入前", desc: "桌面端本地动作边界核验" },
  PostToolUse: { step: 5, title: "工具调用后", desc: "工具返回结果清洗与异常拦截" },
  BeforeAdoption: { step: 6, title: "结果采纳前", desc: "最终输出与提案采纳前复核" },
};

const comparatorLabels: Readonly<Record<HookAstComparator, string>> = {
  eq: "等于",
  ne: "不等于",
  gt: "大于",
  gte: "大于等于",
  lt: "小于",
  lte: "小于等于",
  in: "属于",
  contains: "包含",
};

const fieldLabels: Readonly<Record<string, string>> = {
  "tool.name": "工具名称 (tool.name)",
  "tool.mode": "工具读写模式 (tool.mode)",
  "params.row_limit": "导出行数上限 (params.row_limit)",
  "plugin.status": "插件状态 (plugin.status)",
  "plugin.external_write": "外联写入标记 (plugin.external_write)",
  "budget.estimated_cny": "预估费用元 (budget.estimated_cny)",
  "source.verified": "来源引用已核验 (source.verified)",
  "proposal.requires_approval": "提案需审批 (proposal.requires_approval)",
  "session.authorized": "会话已授权 (session.authorized)",
  "approval.expired": "审批已超期 (approval.expired)",
  "output.recorded": "审计摘要已记录 (output.recorded)",
};

const reasonLabels: Readonly<Record<string, string>> = {
  UNAPPROVED_PLUGIN_BLOCKED: "拦截未上架或未通过审核的插件",
  PLUGIN_SIGNATURE_VERIFIED: "插件签名核验通过，允许进入执行",
  HIGH_BUDGET_CONFIRM_REQUIRED: "预估模型费用超阈值，需人工确认",
  BUDGET_WITHIN_QUOTA: "调用费用在预算配额范围内",
  RAW_SQL_WRITE_DENIED: "企业强制底线：禁止直接执行 SQL 写入",
  STORE_WRITE_APPROVAL_REQUIRED: "涉及门店库存写入，转人工审批",
  TOOL_READ_ALLOWED: "命中只读库存查询放行规则",
  LOCAL_WINDOW_AUTHORIZED: "已授权目标桌面窗口采集",
  TARGET_WINDOW_CHANGED: "检测到桌面目标窗口变化，需重新确认",
  TOOL_OUTPUT_AUDITED: "工具返回结果已脱敏并写入审计",
  MISSING_SOURCE_CITATION: "缺少可靠业务原件引用，阻断采纳",
  CITATION_ACL_VERIFIED: "引用溯源与数据权限核验通过",
  HUMAN_CONFIRM_REQUIRED: "需经人工审批后继续执行",
  SHADOW_EXPORT_DENIED: "大批量数据导出触发拦截",
};

export function formatReasonCode(code: string): string {
  const label = reasonLabels[code];
  return label ? `${label} (${code})` : code;
}

function formatScalar(value: HookAstScalar): string {
  if (value === null) return "空";
  if (typeof value === "boolean") return value ? "是" : "否";
  return String(value);
}

export function formatHookAst(node: HookAstNode): string {
  if (node.op === "all") {
    return node.children.map((child) => formatHookAst(child)).join(" 且 ");
  }
  if (node.op === "any") {
    return `(${node.children.map((child) => formatHookAst(child)).join(" 或 ")})`;
  }
  if (node.op === "not") {
    return `不满足（${formatHookAst(node.child)}）`;
  }
  if (node.op === "cmp") {
    const fieldName = fieldLabels[node.field] ?? node.field;
    const valueText = Array.isArray(node.value)
      ? `[${node.value.map(formatScalar).join("、")}]`
      : formatScalar(node.value);
    return `${fieldName} ${comparatorLabels[node.comparator]} ${valueText}`;
  }
  return "";
}

export function HookPipelineView({
  activePoint,
  onSelectPoint,
  auditRecords,
  activePolicyCount,
}: {
  activePoint: HookMountPoint;
  onSelectPoint: (point: HookMountPoint) => void;
  auditRecords: HookDecisionRecord[];
  activePolicyCount: number;
}) {
  return (
    <div className="gov-pipeline" role="tablist" aria-label="6 阶段拦截管道">
      {MOUNT_POINT_ORDER.map((point) => {
        const meta = MOUNT_POINT_META[point];
        const pointRecords = auditRecords.filter((record) => record.mount_point === point);
        const denyCount = pointRecords.filter((record) => record.decision === "Deny").length;
        const askCount = pointRecords.filter((record) => record.decision === "Ask").length;
        const allowCount = pointRecords.filter((record) => record.decision === "Allow").length;
        const isActive = activePoint === point;
        const cls = [
          "gov-pipeline-step",
          isActive ? "active" : "",
          denyCount > 0 ? "has-deny" : "",
        ]
          .filter(Boolean)
          .join(" ");

        return (
          <button
            key={point}
            type="button"
            role="tab"
            className={cls}
            aria-selected={isActive}
            onClick={() => onSelectPoint(point)}
          >
            <span className="gov-pipeline-index">
              阶段 {meta.step} · {point}
            </span>
            <strong>{meta.title}</strong>
            <span className="caption">{meta.desc}</span>
            <div className="gov-pipeline-stats">
              {isActive && <span className="pill blue">{activePolicyCount} 条规则</span>}
              <span className={`pill ${denyCount > 0 ? "red" : ""}`}>拒绝 {denyCount}</span>
              <span className={`pill ${askCount > 0 ? "amber" : ""}`}>询问 {askCount}</span>
              <span className={`pill ${allowCount > 0 ? "green" : ""}`}>放行 {allowCount}</span>
            </div>
          </button>
        );
      })}
    </div>
  );
}

function sandboxPolicyLabel(sandbox: SandboxProfileDefinition | undefined): string {
  if (!sandbox) return "未匹配沙箱策略";
  return sandbox.network_policy === "EGRESS_DENY"
    ? "完全禁止外网出站"
    : "仅允许白名单域名出站";
}

function compareLimitBadge(currentVal: number, targetVal: number): { label: string; cls: string } {
  if (currentVal === targetVal) return { label: "一致", cls: "" };
  if (currentVal < targetVal) return { label: "收紧", cls: "green" };
  return { label: "放宽", cls: "amber" };
}

function compareNetworkBadge(
  current: SandboxProfileDefinition | undefined,
  target: SandboxProfileDefinition | undefined,
): { label: string; cls: string } {
  if (!current || !target || current.network_policy === target.network_policy) {
    return { label: "一致", cls: "" };
  }
  return current.network_policy === "EGRESS_DENY"
    ? { label: "收紧", cls: "green" }
    : { label: "放宽", cls: "amber" };
}

export function ProfileGovernanceFlow({
  profile,
  sandbox,
  hooks,
  hooksError,
  allProfiles,
  allSandboxes,
}: {
  profile: HarnessProfileRevision;
  sandbox: SandboxProfileDefinition | undefined;
  hooks?: HookPolicyDefinition[] | undefined;
  hooksError?: unknown;
  allProfiles?: HarnessProfileRevision[] | undefined;
  allSandboxes?: SandboxProfileDefinition[] | undefined;
}) {
  const [mode, setMode] = useState<"blueprint" | "compare">("blueprint");
  const otherProfiles = (allProfiles ?? []).filter((item) => item.profile_id !== profile.profile_id);
  const [compareTargetId, setCompareTargetId] = useState("");
  const compareTarget =
    otherProfiles.find((item) => item.profile_id === compareTargetId) ?? otherProfiles[0];
  const compareSandbox = compareTarget
    ? (allSandboxes ?? []).find((item) => item.sandbox_profile_id === compareTarget.sandbox_profile_id)
    : undefined;

  const canaryWidth = Math.min(100, Math.max(0, profile.canary_pct));
  const effectiveHooks = (hooks ?? []).filter(
    (rule) =>
      rule.enabled && (rule.mandatory || profile.hook_policy_ids.includes(rule.policy_id)),
  );
  const hookSummary = hooks
    ? `生效 ${effectiveHooks.length} 条护栏规则`
    : `配置关联 ${profile.hook_policy_ids.length} 条 Hook 策略`;

  return (
    <section
      className="panel panel-pad section-space"
      aria-label="Harness 治理闭环概览"
    >
      <div className="panel-head">
        <h2>
          治理闭环与执行蓝图（{profile.code} · {profile.revision}）
        </h2>
        <div className="actions">
          <button
            type="button"
            className={`tab ${mode === "blueprint" ? "active" : ""}`}
            aria-pressed={mode === "blueprint"}
            onClick={() => setMode("blueprint")}
          >
            执行蓝图
          </button>
          {otherProfiles.length > 0 && (
            <button
              type="button"
              className={`tab ${mode === "compare" ? "active" : ""}`}
              aria-pressed={mode === "compare"}
              onClick={() => setMode("compare")}
            >
              配置对比
            </button>
          )}
          <Pill value={profile.status} />
        </div>
      </div>

      {mode === "blueprint" || !compareTarget ? (
        <>
          <div className="gov-blueprint-summary">
            当前运行摘要：该配置处于「{profile.status}」状态（{profile.canary_pct}% 灰度），最多运行{" "}
            {profile.max_turns} 轮 / {profile.max_tool_calls} 次工具调用，连续{" "}
            {profile.no_progress_limit} 次无进展自动熔断，{hookSummary}，隔离沙箱策略为「
            {sandboxPolicyLabel(sandbox)}」。
          </div>

          <div className="gov-blueprint-frame">
            <div className="gov-item-head">
              <strong>运行配额与执行阶段策略</strong>
              <span className="caption">版本 v{profile.version}</span>
            </div>
            <div className="gov-blueprint-guards">
              <span className="gov-blueprint-guard">
                <span className="caption">轮次上限</span>
                <strong>{profile.max_turns} 轮</strong>
              </span>
              <span className="gov-blueprint-guard">
                <span className="caption">工具上限</span>
                <strong>{profile.max_tool_calls} 次</strong>
              </span>
              <span className="gov-blueprint-guard">
                <span className="caption">无进展熔断</span>
                <strong>{profile.no_progress_limit} 次</strong>
              </span>
              <span className="gov-blueprint-guard">
                <span className="caption">执行时限</span>
                <strong>{profile.max_wall_sec} 秒</strong>
              </span>
              <span className="gov-blueprint-guard">
                <span className="caption">上下文配额</span>
                <strong>{profile.context_token_budget.toLocaleString()} Token</strong>
              </span>
            </div>

            {hooksError !== undefined && hooksError !== null && (
              <div className="gov-callout-warn">
                Hook 策略明细暂未加载，当前仅展示已挂载策略数量（{profile.hook_policy_ids.length} 条）。
              </div>
            )}

            <div className="gov-blueprint-stages-scroll">
              <div className="gov-blueprint-stages" role="region" aria-label="受控执行 6 阶段蓝图">
                {MOUNT_POINT_ORDER.map((point) => {
                  const meta = MOUNT_POINT_META[point];
                  const stageRules = effectiveHooks.filter((rule) => rule.mount_point === point);
                  const stageClass = `gov-blueprint-stage ${stageRules.length > 0 ? "has-rules" : "is-empty"}`;
                  return (
                    <div className={stageClass} key={point}>
                      <div>
                        <span className="gov-pipeline-index">
                          阶段 {meta.step} · {point}
                        </span>
                        <div>
                          <strong>{meta.title}</strong>
                        </div>
                      </div>
                      {stageRules.length === 0 ? (
                        <span className="caption">
                          {hooks ? "默认放行（无专属拦截）" : "待加载规则"}
                        </span>
                      ) : (
                        stageRules.map((rule) => (
                          <div className="gov-blueprint-rule" key={rule.policy_id}>
                            <div className="gov-item-head">
                              <strong>{rule.name}</strong>
                              <Pill value={rule.decision} />
                            </div>
                            <div>
                              {rule.mandatory ? (
                                <span className="pill blue">企业强制底线</span>
                              ) : (
                                <span className="pill">已挂载</span>
                              )}
                            </div>
                            <span className="caption">条件：{formatHookAst(rule.ast)}</span>
                          </div>
                        ))
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="gov-blueprint-bottom section-space">
            <div className="gov-sandbox-box">
              <span className="caption">隔离沙箱安全边界（OSS07）</span>
              <strong>{sandbox ? sandbox.code : profile.sandbox_profile_id}</strong>
              {sandbox ? (
                <>
                  <div>
                    <Pill value={sandbox.network_policy} />{" "}
                    <span className="caption">{sandboxPolicyLabel(sandbox)}</span>
                  </div>
                  <span className="caption">
                    {sandbox.runtime_kind} · {sandbox.cpu_millicores}m / {sandbox.memory_mib} MiB · 超时{" "}
                    {sandbox.timeout_sec}s
                  </span>
                </>
              ) : (
                <span className="caption">未匹配到沙箱详情</span>
              )}
            </div>
            <div className="gov-flow-card">
              <span className="caption">离线门禁与灰度发布</span>
              <div>
                <Pill value={profile.offline_gate_status} />
              </div>
              <strong>{profile.canary_pct}% 灰度比例</strong>
              <div className="gov-canary-bar" aria-label={`灰度比例 ${profile.canary_pct}%`}>
                <div className="gov-canary-fill" style={{ width: `${canaryWidth}%` }} />
              </div>
              <span className="caption">已绑定 {profile.bound_application_count} 个上线应用</span>
            </div>
          </div>
        </>
      ) : (
        <div role="region" aria-label="配置版本对比">
          <label className="field" style={{ maxWidth: 360, marginBottom: 12 }}>
            <span>对比目标 Profile</span>
            <select
              value={compareTarget.profile_id}
              onChange={(event) => setCompareTargetId(event.target.value)}
            >
              {otherProfiles.map((item) => (
                <option key={item.profile_id} value={item.profile_id}>
                  {item.code} · {item.name} ({item.revision})
                </option>
              ))}
            </select>
          </label>
          <div className="table-wrap">
            <table className="gov-compare-table">
              <thead>
                <tr>
                  <th scope="col">配置项</th>
                  <th scope="col">
                    当前（{profile.code} · {profile.revision}）
                  </th>
                  <th scope="col">
                    目标（{compareTarget.code} · {compareTarget.revision}）
                  </th>
                  <th scope="col">约束变化</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>配置状态与离线门禁</td>
                  <td>
                    <Pill value={profile.status} /> <Pill value={profile.offline_gate_status} />
                  </td>
                  <td>
                    <Pill value={compareTarget.status} />{" "}
                    <Pill value={compareTarget.offline_gate_status} />
                  </td>
                  <td>{profile.status === compareTarget.status ? "一致" : "状态不同"}</td>
                </tr>
                {(
                  [
                    ["最大推理轮次", profile.max_turns, compareTarget.max_turns, "轮"],
                    ["最大工具调用", profile.max_tool_calls, compareTarget.max_tool_calls, "次"],
                    ["无进展终止次数", profile.no_progress_limit, compareTarget.no_progress_limit, "次"],
                    ["单次执行时限", profile.max_wall_sec, compareTarget.max_wall_sec, "秒"],
                    ["上下文 Token 配额", profile.context_token_budget, compareTarget.context_token_budget, "Token"],
                  ] as const
                ).map(([label, curr, targetVal, unit]) => {
                  const diff = compareLimitBadge(curr, targetVal);
                  return (
                    <tr key={label}>
                      <td>{label}</td>
                      <td>
                        {curr.toLocaleString()} {unit}
                      </td>
                      <td>
                        {targetVal.toLocaleString()} {unit}
                      </td>
                      <td>
                        <span className={`pill ${diff.cls}`}>{diff.label}</span>
                      </td>
                    </tr>
                  );
                })}
                <tr>
                  <td>挂载 Hook 策略数</td>
                  <td>{profile.hook_policy_ids.length} 条</td>
                  <td>{compareTarget.hook_policy_ids.length} 条</td>
                  <td>
                    <span
                      className={`pill ${
                        profile.hook_policy_ids.length > compareTarget.hook_policy_ids.length
                          ? "green"
                          : profile.hook_policy_ids.length < compareTarget.hook_policy_ids.length
                            ? "amber"
                            : ""
                      }`}
                    >
                      {profile.hook_policy_ids.length > compareTarget.hook_policy_ids.length
                        ? "收紧"
                        : profile.hook_policy_ids.length < compareTarget.hook_policy_ids.length
                          ? "放宽"
                          : "一致"}
                    </span>
                  </td>
                </tr>
                <tr>
                  <td>沙箱网络隔离</td>
                  <td>
                    {sandbox ? `${sandbox.code} (${sandboxPolicyLabel(sandbox)})` : profile.sandbox_profile_id}
                  </td>
                  <td>
                    {compareSandbox
                      ? `${compareSandbox.code} (${sandboxPolicyLabel(compareSandbox)})`
                      : compareTarget.sandbox_profile_id}
                  </td>
                  <td>
                    {(() => {
                      const netDiff = compareNetworkBadge(sandbox, compareSandbox);
                      return <span className={`pill ${netDiff.cls}`}>{netDiff.label}</span>;
                    })()}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}

export function ReplayDiffComparison({
  diff,
  steps,
}: {
  diff: TrajectoryReplayDiff;
  steps: TrajectoryStepObservation[];
}) {
  const stepByIndex = new Map(steps.map((step) => [step.step_index, step]));
  const matched = diff.step_diffs.filter((item) => item.diff_kind === "MATCHED").length;
  const changed = diff.step_diffs.filter((item) => item.diff_kind === "CHANGED").length;
  const blocked = diff.step_diffs.filter((item) => item.diff_kind === "BLOCKED").length;

  return (
    <section className="section-space" aria-label="确定性回放并排对比">
      <h3>固定 Hook 观察对比</h3>
      <div className="gov-replay-summary">
        <span className="pill green">一致 {matched}</span>
        <span className="pill amber">变更 {changed}</span>
        <span className="pill red">阻断 {blocked}</span>
        <span>外部写入次数 {diff.external_write_count}</span>
        <span>
          Token 差值 {diff.token_delta > 0 ? `+${diff.token_delta}` : diff.token_delta}
        </span>
      </div>
      <div className="gov-inline-list">
        {diff.step_diffs.map((step) => {
          const baseStep = stepByIndex.get(step.step_index);
          const kindClass = step.diff_kind.toLowerCase();
          return (
            <div className={`gov-replay-card ${kindClass}`} key={step.step_index}>
              <div className="gov-item-head">
                <strong>
                  步骤 {step.step_index}
                  {baseStep ? ` · ${baseStep.node_name}` : ""}
                </strong>
                <Pill value={step.diff_kind} />
              </div>
              <div className="gov-replay-cols">
                <div className="gov-replay-col">
                  <div className="caption">基线执行</div>
                  <div>{step.base_summary}</div>
                </div>
                <div className="gov-replay-col">
                  <div className="caption">回放结果</div>
                  <div>{step.replay_summary}</div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

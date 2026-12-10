import { useEffect, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import type {
  HarnessProfilePatchInput, HarnessProfileRevision, HookPolicyDefinition, SandboxProfileDefinition,
} from "@senly/contracts/governance-upgrade-v1.8.0";
import { Ajv2020 } from "ajv/dist/2020.js";
import { fullFormats } from "ajv-formats/dist/formats.js";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import { arrayValidator } from "../../lib/schema";
import { base, useHarnessList, useHarnessPatch, useHarnessWrite } from "./data";
import { Metric, Pill } from "./elements";
import { MOUNT_POINT_ORDER, ProfileGovernanceFlow } from "./harness-visuals";

const validateHooks = arrayValidator<HookPolicyDefinition>(
  "urn:senly:lld:governance-upgrade:1.8.0",
  ["HookPolicyDefinition"],
);

interface OfflineEvaluationOption {
  evaluation_id: string;
  application_id: string;
  application_name: string;
  application_revision: string;
  verdict: string;
  gate_eligible: boolean;
  completed_at: string;
}

interface CurrentProfileBinding {
  application_id: string;
  active_profile_id: string;
  canary_profile_id: string | null;
  version: string;
}

interface ProfileBindingTarget {
  profile_id: string;
  profile_code: string;
  profile_revision: string;
  offline_evaluation_id: string | null;
  application_id: string | null;
  application_name: string | null;
  application_revision: string | null;
  verdict: string | null;
  completed_at: string | null;
  authority_revoked: boolean;
  current_binding: CurrentProfileBinding | null;
}

const harnessAjv = new Ajv2020({ strict: false });
for (const [name, format] of Object.entries(fullFormats)) harnessAjv.addFormat(name, format);
const uuidSchema = { type: "string", format: "uuid" };
const validateOfflineEvaluations = harnessAjv.compile<OfflineEvaluationOption[]>({
  type: "array",
  items: {
    type: "object",
    additionalProperties: false,
    required: [
      "evaluation_id", "application_id", "application_name",
      "application_revision", "verdict", "gate_eligible", "completed_at",
    ],
    properties: {
      evaluation_id: uuidSchema,
      application_id: uuidSchema,
      application_name: { type: "string", minLength: 1 },
      application_revision: { type: "string" },
      verdict: { type: "string", minLength: 1 },
      gate_eligible: { type: "boolean" },
      completed_at: { type: "string", format: "date-time" },
    },
  },
});
const validateBindingTarget = harnessAjv.compile<ProfileBindingTarget>({
  type: "object",
  additionalProperties: false,
  required: [
    "profile_id", "profile_code", "profile_revision", "offline_evaluation_id",
    "application_id", "application_name", "application_revision", "verdict",
    "completed_at", "authority_revoked", "current_binding",
  ],
  properties: {
    profile_id: uuidSchema,
    profile_code: { type: "string", minLength: 1 },
    profile_revision: { type: "string", minLength: 1 },
    offline_evaluation_id: { anyOf: [uuidSchema, { type: "null" }] },
    application_id: { anyOf: [uuidSchema, { type: "null" }] },
    application_name: { type: ["string", "null"] },
    application_revision: { type: ["string", "null"] },
    verdict: { type: ["string", "null"] },
    completed_at: { anyOf: [{ type: "string", format: "date-time" }, { type: "null" }] },
    authority_revoked: { type: "boolean" },
    current_binding: {
      anyOf: [
        {
          type: "object",
          additionalProperties: false,
          required: ["application_id", "active_profile_id", "canary_profile_id", "version"],
          properties: {
            application_id: uuidSchema,
            active_profile_id: uuidSchema,
            canary_profile_id: { anyOf: [uuidSchema, { type: "null" }] },
            version: { type: "string", minLength: 1 },
          },
        },
        { type: "null" },
      ],
    },
  },
});

const fields = [
  ["max_turns", "hp-turns", "最大推理轮次", 1, 100],
  ["max_tool_calls", "hp-tools", "最大工具调用", 1, 200],
  ["max_wall_sec", "hp-wall", "执行时限（秒）", 10, 3600],
  ["no_progress_limit", "hp-noprogress", "无进展终止次数", 1, 10],
  ["context_token_budget", "hp-tokens", "上下文 Token 配额", 1000, 2000000],
  ["canary_pct", "hp-canary", "灰度比例（%）", 0, 100],
] as const;
type Editable = Exclude<keyof HarnessProfilePatchInput, "expected_version">;
type Edit = Partial<Record<Editable, string>>;

export default function ProfilesPage(props: ScreenProps) {
  const profiles = useHarnessList<HarnessProfileRevision>(props, "profiles", "HarnessProfileRevision");
  const sandboxes = useHarnessList<SandboxProfileDefinition>(props, "sandboxes", "SandboxProfileDefinition");
  const allHooks = useQuery({
    enabled: props.workbench !== "employee" && Boolean(profiles.data),
    queryKey: resourceKey(props.context, "harness-all-hooks"),
    queryFn: async ({ signal }) => {
      const lists = await Promise.all(
        MOUNT_POINT_ORDER.map((point) =>
          props.api.read(`${base}/hooks?mount_point=${point}`, validateHooks, signal),
        ),
      );
      return lists.flat();
    },
  });
  const [selected, setSelected] = useState(props.params.get("record"));
  const items = profiles.data ?? [];
  const profile = items.find(item => item.profile_id === selected) ?? items[0];
  if (props.workbench === "employee") return <StatusPanel state="denied" />;
  if (profiles.error) return <ErrorPanel error={profiles.error} onRead={profiles.refetch} />;
  if (sandboxes.error) return <ErrorPanel error={sandboxes.error} onRead={sandboxes.refetch} />;
  if (profiles.isPending || sandboxes.isPending) return <StatusPanel state="loading" />;
  if (!profile) return <StatusPanel state="empty" title="当前组织没有 Harness Profile" />;
  const passed = items.filter(item => item.offline_gate_status === "Passed").length;
  const activeSandbox = sandboxes.data?.find(item => item.sandbox_profile_id === profile.sandbox_profile_id);

  return <>
    <div className="metric-grid">
      <Metric symbol="sliders-horizontal" label="已登记 Profile" value={items.length}
        detail={`生效 ${items.filter(item => ["Active", "Canary"].includes(item.status)).length}`} />
      <Metric symbol="shield-check" label="离线门禁通过率" value={`${Math.round(100 * passed / items.length)}%`}
        detail={`阻断草稿 ${items.length - passed}`} />
      <Metric symbol="clock" label="最大执行期限" value={`${profile.max_wall_sec}s`}
        detail={`无进展 ${profile.no_progress_limit} 次停止`} />
      <Metric symbol="layers" label="上下文预算上限" value={profile.context_token_budget.toLocaleString()} detail="Token" />
    </div>
    <ProfileGovernanceFlow
      profile={profile}
      sandbox={activeSandbox}
      hooks={allHooks.data}
      hooksError={allHooks.error}
      allProfiles={items}
      allSandboxes={sandboxes.data}
    />
    <div className="gov-split section-space">
      <section className="panel">
        <div className="panel-head panel-pad">
          <h2>HarnessProfile 版本目录</h2>
        </div>
        <div className="table-wrap"><table>
          <thead><tr><th>编号与名称</th><th>修订</th><th>门禁</th><th>灰度</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>{items.map(item => <tr key={item.profile_id}>
            <td><button className="table-record" type="button" onClick={() => setSelected(item.profile_id)}>
              {item.code} · {item.name}</button></td>
            <td>{item.revision}</td><td><Pill value={item.offline_gate_status} /></td>
            <td>{item.canary_pct}%</td><td><Pill value={item.status} /></td>
            <td><button className="text-button" type="button" onClick={() => setSelected(item.profile_id)}>配置</button></td>
          </tr>)}</tbody>
        </table></div>
      </section>
      <ProfileEditor key={`${profile.profile_id}:${props.context.organization_id}:${props.context.request_epoch}`}
        props={props} profile={profile} sandboxes={sandboxes.data ?? []}
        reload={async () => { await profiles.refetch(); }} />
    </div>
  </>;
}

function ProfileEditor({ props, profile, sandboxes, reload }: {
  props: ScreenProps;
  profile: HarnessProfileRevision;
  sandboxes: SandboxProfileDefinition[];
  reload: () => Promise<void>;
}) {
  const patch = useHarnessPatch(props);
  const write = useHarnessWrite(props);
  const [edit, setEdit] = useState<Edit>({});
  const [baseVersion, setBaseVersion] = useState(profile.version);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [evalSearch, setEvalSearch] = useState("");
  const [selectedEvalId, setSelectedEvalId] = useState("");
  const [canaryBind, setCanaryBind] = useState(false);
  const draft = profile.status === "Draft";
  const canary = profile.status === "Canary";
  const immutable = !draft && !canary;
  const conflict = error instanceof ApiError && error.envelope.code === "VERSION_CONFLICT";
  const reviewer = props.workbench === "governance";

  const evalOptions = useQuery({
    enabled: draft,
    queryKey: resourceKey(props.context, "harness-offline-evaluations", [profile.profile_id, evalSearch.trim()]),
    queryFn: ({ signal }) => {
      const qs = evalSearch.trim() ? `?q=${encodeURIComponent(evalSearch.trim())}` : "";
      return props.api.read(`${base}/offline-evaluations${qs}`, validateOfflineEvaluations, signal);
    },
  });

  const needsBindingTarget = profile.offline_gate_status === "Passed"
    && ["Published", "Active", "Canary"].includes(profile.status);
  const bindingTarget = useQuery({
    enabled: needsBindingTarget,
    queryKey: resourceKey(props.context, "harness-binding-target", [profile.profile_id, profile.version]),
    queryFn: ({ signal }) => props.api.read(
      `${base}/profiles/${profile.profile_id}/binding-target`,
      validateBindingTarget, signal,
    ),
  });

  useEffect(() => {
    if (!evalOptions.data) {
      if (evalOptions.isError) setSelectedEvalId("");
      return;
    }
    if (selectedEvalId && !evalOptions.data.some(item => item.evaluation_id === selectedEvalId)) {
      setSelectedEvalId("");
    }
  }, [evalOptions.data, evalOptions.isError, selectedEvalId]);

  async function transition(action: string, body: object) {
    setBusy(true);
    setError(null);
    try {
      await write<HarnessProfileRevision>(`profiles/${profile.profile_id}/${action}`, body,
        "HarnessProfileRevision", action === "clone" ? undefined : profile.version);
      await reload();
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }

  function change(key: Editable, value: string) {
    if (!Object.keys(edit).length) setBaseVersion(profile.version);
    setEdit(items => ({ ...items, [key]: value }));
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || immutable || conflict) return;
    const body: HarnessProfilePatchInput = { expected_version: baseVersion };
    for (const [key] of fields) {
      const value = edit[key];
      if (value !== undefined && (!canary || key === "canary_pct")) body[key] = Number(value);
    }
    if (draft && edit.sandbox_profile_id) body.sandbox_profile_id = edit.sandbox_profile_id;
    setBusy(true);
    setError(null);
    try {
      await patch<HarnessProfileRevision>(`profiles/${profile.profile_id}`, body, baseVersion, "HarnessProfileRevision");
      await reload();
      setEdit({});
    } catch (failure) {
      setError(failure);
      if (failure instanceof ApiError && failure.envelope.code === "VERSION_CONFLICT") await reload();
    } finally {
      setBusy(false);
    }
  }

  const candidateEvals = evalOptions.data ?? [];
  const chosenEval = candidateEvals.find(item => item.evaluation_id === selectedEvalId) ?? null;
  const target = bindingTarget.data;

  return <aside className="panel panel-pad">
    <div className="panel-head"><h2>{profile.code} 参数与灰度控制</h2><Pill value={profile.status} /></div>
    <form onSubmit={save}>
      <div className="form-grid one-column">
        {fields.map(([key, id, label, min, max]) => <label className="field" key={key}>
          <span>{label}</span>
          <input id={id} type="number" required min={min} max={max}
            disabled={immutable || (canary && key !== "canary_pct")}
            value={edit[key] ?? profile[key]} onChange={event => change(key, event.currentTarget.value)} />
        </label>)}
        <label className="field"><span>隔离沙箱 Profile</span>
          <select id="hp-sandbox" disabled={!draft} value={edit.sandbox_profile_id ?? profile.sandbox_profile_id}
            onChange={event => change("sandbox_profile_id", event.currentTarget.value)}>
            {sandboxes.map(item => <option key={item.sandbox_profile_id} value={item.sandbox_profile_id}
              disabled={!item.enabled}>{item.code} ({item.runtime_kind})</option>)}
          </select>
        </label>
      </div>
      <div className="form-actions">
        <button className="button primary" type="submit" disabled={immutable || busy || conflict || !Object.keys(edit).length}>保存配置</button>
      </div>
    </form>
    <form className="section-space" onSubmit={event => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      void transition("clone", { revision: String(fields.get("revision")).trim() });
    }}>
      <label className="field"><span>新草稿修订</span><input name="revision" required maxLength={64} /></label>
      <button className="button" type="submit" disabled={busy}>克隆草稿</button>
    </form>
    {draft && <form className="section-space" onSubmit={event => {
      event.preventDefault();
      if (!chosenEval) return;
      void transition("validate", { evaluation_id: chosenEval.evaluation_id });
    }}>
      <label className="field"><span>检索离线评估</span>
        <input type="search" aria-label="检索离线评估" placeholder="输入应用名称或评估编号"
          value={evalSearch} onChange={event => setEvalSearch(event.currentTarget.value)} />
      </label>
      {evalOptions.isPending && <StatusPanel state="loading" />}
      {evalOptions.isError && <ErrorPanel error={evalOptions.error} onRead={() => void evalOptions.refetch()} />}
      {!evalOptions.isPending && !evalOptions.isError && candidateEvals.length === 0 &&
        <StatusPanel state="empty" title="未检索到可用离线评估">
          <p className="caption">当前组织与岗位下没有匹配的离线评估记录。</p>
        </StatusPanel>}
      {!evalOptions.isPending && !evalOptions.isError && candidateEvals.length > 0 && <div className="gov-inline-list">
        {candidateEvals.map(item => <label className="gov-rule-row" key={item.evaluation_id}>
          <div>
            <input type="radio" name="selected-evaluation" value={item.evaluation_id}
              checked={selectedEvalId === item.evaluation_id}
              onChange={() => setSelectedEvalId(item.evaluation_id)} />
            {" "}<strong>{item.application_name}</strong>（修订 {item.application_revision || "—"}）
            <div className="caption">
              评估编号：<code>{item.evaluation_id}</code> · 应用编号：<code>{item.application_id}</code> · 完成时间：{new Date(item.completed_at).toLocaleString("zh-CN")}
            </div>
          </div>
          <Pill value={item.verdict} />
        </label>)}
      </div>}
      <div className="form-actions section-space">
        <button className="button" type="submit" disabled={busy || !chosenEval || evalOptions.isError}>核验离线门禁</button>
      </div>
    </form>}
    {reviewer && profile.status === "ReviewPending" && <button className="button primary section-space"
      type="button" disabled={busy} onClick={() => void transition("publish", {})}>独立签核发布</button>}
    {needsBindingTarget && <section className="section-space" aria-label="已评估应用绑定信息">
      {bindingTarget.isPending && <StatusPanel state="loading" />}
      {bindingTarget.isError && <ErrorPanel error={bindingTarget.error} onRead={() => void bindingTarget.refetch()} />}
      {target?.authority_revoked && <p className="gov-callout-error" role="alert">
        关联离线评估或应用的读取权限已撤销或记录不可用，当前无法确认绑定目标。
      </p>}
      {target && !target.authority_revoked && target.application_id && <>
        <dl className="facts">
          <div><dt>已评估应用</dt><dd>{target.application_name}（<code>{target.application_id}</code>）</dd></div>
          <div><dt>评估应用修订</dt><dd>{target.application_revision || "—"}</dd></div>
          <div><dt>核验离线评估</dt><dd><code>{target.offline_evaluation_id}</code>（{target.verdict}）</dd></div>
          {target.current_binding && <div><dt>当前应用绑定</dt><dd>
            生效配置：<code>{target.current_binding.active_profile_id}</code>
            {target.current_binding.canary_profile_id ? <> · 灰度配置：<code>{target.current_binding.canary_profile_id}</code></> : null}
          </dd></div>}
        </dl>
        {reviewer && profile.status === "Published" && <form className="section-space" onSubmit={event => {
          event.preventDefault();
          if (!target.application_id) return;
          void transition("bind", { application_id: target.application_id, canary: canaryBind });
        }}>
          <label><input name="canary" type="checkbox" checked={canaryBind}
            onChange={event => setCanaryBind(event.currentTarget.checked)} /> 灰度发布</label>
          <div className="form-actions">
            <button className="button primary" type="submit" disabled={busy}>确认绑定应用</button>
          </div>
        </form>}
      </>}
    </section>}
    {reviewer && canary && <button className="button section-space" type="button" disabled={busy}
      onClick={() => void transition("rollback", {})}>回滚灰度</button>}
    {immutable && <p className="caption">不可变保护（BR31）。当前修订只读。</p>}
    {profile.offline_gate_status !== "Passed" && <p className="caption">离线门禁通过后才可提交发布。</p>}
    {error !== null && <ErrorPanel error={error} />}
    {conflict && <div className="gov-conflict" role="alert">
      <h3>配置版本已更新</h3>
      <div className="table-wrap"><table>
        <thead><tr><th>字段</th><th>服务端当前值</th><th>本地修改</th></tr></thead>
        <tbody>{Object.entries(edit).map(([name, value]) => <tr key={name}>
          <td>{fields.find(([key]) => key === name)?.[2] ?? "隔离沙箱 Profile"}</td>
          <td>{profile[name as Editable]}</td><td>{value}</td>
        </tr>)}</tbody>
      </table></div>
      <button className="button" type="button" onClick={() => {
        setBaseVersion(profile.version);
        setError(null);
      }}>保留输入并使用当前版本</button>
    </div>}
  </aside>;
}

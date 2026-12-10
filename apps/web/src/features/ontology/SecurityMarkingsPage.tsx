import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ObjectTypeDefinition, SecurityMarkingRule,
  SecuritySimulationResult } from "@senly/contracts/governance-upgrade-v1.8.0";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import { ontologyPath, ontologyValidator, readOntologyList } from "./governance-api";
import { GovernanceDialog, GovernanceEmpty } from "./governance-shared";
import { SecurityPermissionMatrix } from "./ontology-visuals";

const validateType = ontologyValidator<ObjectTypeDefinition>("ObjectTypeDefinition");
const validateMarking = ontologyValidator<SecurityMarkingRule>("SecurityMarkingRule");
const validateSimulation = ontologyValidator<SecuritySimulationResult>("SecuritySimulationResult");
const personas = [
  ["SOUTH_SUPPLY", "华南供应链经理（具备机密成本权限）"],
  ["EAST_MANAGER", "华东门店店长（仅本店常规库存）"],
  ["CLERK", "普通门店店员（受限基础查询）"],
] as const;

function MarkingEditor({ api, context, current, onClose, onSave }: Pick<ScreenProps, "api" | "context"> & {
  current: SecurityMarkingRule | null;
  onClose: () => void;
  onSave: () => void;
}) {
  const [scope, setScope] = useState<SecurityMarkingRule["target_scope"]>(current?.target_scope ?? "OBJECT");
  const save = useMutation({ mutationFn: (body: SecurityMarkingRule) => {
    const signal = new AbortController().signal;
    return current
      ? api.patchVersioned(`${ontologyPath}/markings/${current.marking_id}`, body, crypto.randomUUID(),
          current.version, validateMarking, signal)
      : api.write(`${ontologyPath}/markings`, body, crypto.randomUUID(), validateMarking, signal);
  }, onSuccess: onSave });
  return <GovernanceDialog title={current ? "编辑安全标记" : "新增安全标记"} onClose={onClose}>
    <form onSubmit={(event) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const roles = String(form.get("roles")).split(",").map((item) => item.trim()).filter(Boolean);
      const [firstRole, ...otherRoles] = roles;
      if (firstRole === undefined) return;
      save.mutate({
        environment_id: context.environment_id, organization_id: context.organization_id,
        marking_id: current?.marking_id ?? crypto.randomUUID(), version: current?.version ?? "1",
        target_scope: scope, target_ref: current?.target_ref ?? String(form.get("target")),
        allowed_roles: [firstRole, ...otherRoles],
        deny_policy: form.get("policy") === "REDACT_FIELD" ? "REDACT_FIELD" : "DENY_403_TRUNCATE",
      });
    }}>
      <label className="field"><span>级别</span><select disabled={current !== null} value={scope}
        onChange={(event) => setScope(event.target.value as SecurityMarkingRule["target_scope"])}>
        <option>OBJECT</option><option>PROPERTY</option><option>LINK</option>
      </select></label>
      <label className="field"><span>目标作用域</span><input name="target" maxLength={256}
        defaultValue={current?.target_ref} readOnly={current !== null} required /></label>
      <label className="field"><span>授权岗位（以逗号分隔）</span>
        <input name="roles" defaultValue={current?.allowed_roles.join(", ")} required /></label>
      <label className="field"><span>越权处理策略</span><select name="policy" defaultValue={current?.deny_policy}>
        <option value="DENY_403_TRUNCATE">拒绝并截断</option>
        {scope === "PROPERTY" && <option value="REDACT_FIELD">剔除属性</option>}
      </select></label>
      {save.error && <ErrorPanel error={save.error} operation="write" />}
      <div className="form-actions"><button className="button primary" disabled={save.isPending}>保存安全标记</button></div>
    </form>
  </GovernanceDialog>;
}

export function SecurityMarkingsPage(props: ScreenProps) {
  const { api, context } = props;
  const [objectID, setObjectID] = useState("");
  const [persona, setPersona] = useState<string>(personas[0][0]);
  const [editing, setEditing] = useState<SecurityMarkingRule | null | undefined>();
  const client = useQueryClient();
  const key = resourceKey(context, "ontology-markings");
  const rules = useQuery({ queryKey: key, queryFn: ({ signal }) => readOntologyList(api, "markings", validateMarking, signal) });
  const objects = useQuery({ queryKey: resourceKey(context, "ontology-types"), queryFn: ({ signal }) =>
    readOntologyList(api, "types", validateType, signal), });
  const target = objects.data?.find((item) => item.object_type_id === objectID) ?? objects.data?.[0];
  const simulation = useQuery({
    queryKey: resourceKey(context, "ontology-markings-simulation", [target?.object_type_id, persona, rules.dataUpdatedAt]),
    enabled: Boolean(target) && Boolean(rules.data),
    queryFn: ({ signal }) => {
      if (!target) throw new Error("需要选择本体对象");
      return api.write(`${ontologyPath}/markings/simulate`, {
        object_type_id: target.object_type_id, persona_code: persona,
      }, crypto.randomUUID(), validateSimulation, signal);
    },
  });
  const error = rules.error ?? objects.error;
  if (error) return <ErrorPanel error={error} />;
  if (!rules.data || !objects.data) return <StatusPanel state="loading" />;
  return <>
    {target && <SecurityPermissionMatrix
      object={target}
      rules={rules.data}
      personas={personas}
      selectedPersona={persona}
      onSelectPersona={setPersona}
      onSelectRule={(rule) => setEditing(rule)}
    />}
    <div className="gov-split section-space">
      <section className="panel">
        <div className="panel-head panel-pad" style={{ marginBottom: 0 }}>
          <h2>SecurityMarking 规则矩阵</h2>
          <button className="button" type="button" onClick={() => setEditing(null)}>新增安全标记</button>
        </div>
        {!rules.data.length && <GovernanceEmpty>当前范围没有安全标记。</GovernanceEmpty>}
        <div className="table-wrap"><table>
          <thead><tr><th>标记</th><th>目标作用域</th><th>级别</th><th>授权条件</th><th>越权处理策略</th></tr></thead>
          <tbody>{rules.data.map((item) => <tr key={item.marking_id}>
            <td><button type="button" className="table-record" title={item.marking_id} onClick={() => setEditing(item)}>
              标记 · {item.target_ref}</button></td>
            <td><code>{item.target_ref}</code></td><td>{item.target_scope}</td><td>{item.allowed_roles.join(", ")}</td>
            <td><span className={`pill ${item.deny_policy === "REDACT_FIELD" ? "amber" : "red"}`}>{item.deny_policy}</span></td>
          </tr>)}</tbody>
        </table></div>
      </section>
      <aside className="panel panel-pad">
        <div className="panel-head"><h2>权限越权只读试算</h2><span className="pill blue">仅预览</span></div>
        {!target && <GovernanceEmpty>当前范围没有可试算的本体对象。</GovernanceEmpty>}
        {target && <>
          <label className="field"><span>目标对象</span><select value={target.object_type_id}
            onChange={(event) => setObjectID(event.target.value)}>
            {objects.data.map((item) => <option key={item.object_type_id} value={item.object_type_id}>{item.name}</option>)}
          </select></label>
          <label className="field"><span>模拟访问身份</span><select id="sim-persona" value={persona}
            onChange={(event) => setPersona(event.target.value)}>
            {personas.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
          </select></label>
          {simulation.isLoading && <StatusPanel state="loading" />}
          {simulation.error instanceof ApiError && simulation.error.status === 403
            && simulation.error.envelope.code === "ONTOLOGY_SCOPE_DENIED"
            ? <p role="status" className="gov-callout-warn">试算结果：当前模拟岗位无权读取此对象或关系。</p>
            : simulation.error && <ErrorPanel error={simulation.error} />}
          {simulation.data && <>
            <div className="section-space">
              <h3>可见字段（{simulation.data.visible_fields.length}/{target.properties.length}）</h3>
              <div className="gov-code-pre">{target.properties.filter((field) => simulation.data.visible_fields.includes(field.field_name))
                .map((field) => `${field.field_name} (${field.data_type})`).join("\n")}</div>
            </div>
            <div className="section-space"><h3>安全拦截结果</h3>
              {simulation.data.redacted_fields.length > 0 && <div className="gov-callout-warn">
                已剔除受限属性 {simulation.data.redacted_fields.join(", ")}（MARKING_REDACTED）
              </div>}
              <div className={`section-space ${simulation.data.cross_link_allowed ? "saved-status" : "gov-callout-error"}`}>
                {simulation.data.cross_link_allowed ? "当前标记允许关系遍历" : `403 ${simulation.data.denial_code}，已截断受限路径`}
              </div>
            </div>
          </>}
        </>}
      </aside>
    </div>
    {editing !== undefined && <MarkingEditor {...props} current={editing} onClose={() => setEditing(undefined)}
      onSave={() => { setEditing(undefined); void client.invalidateQueries({ queryKey: key }); }} />}
  </>;
}

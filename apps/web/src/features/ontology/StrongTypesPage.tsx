import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ActionTypeDefinition, InterfaceDefinition, LinkTypeDefinition, ObjectTypeDefinition,
  OntologyPack, PropertyDataType, StrongTypedProperty } from "@senly/contracts/governance-upgrade-v1.8.0";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { checked } from "../../lib/schema";
import { downloadPack, ontologyArrayValidator, ontologyPath, ontologyValidator, readOntologyList } from "./governance-api";
import { GovernanceDialog, GovernanceEmpty } from "./governance-shared";
import { OntologyGraphView } from "./ontology-visuals";

const validateType = ontologyValidator<ObjectTypeDefinition>("ObjectTypeDefinition");
const validateLink = ontologyValidator<LinkTypeDefinition>("LinkTypeDefinition");
const validateInterface = ontologyValidator<InterfaceDefinition>("InterfaceDefinition");
const validateAction = ontologyValidator<ActionTypeDefinition>("ActionTypeDefinition");
const validatePack = ontologyValidator<OntologyPack>("OntologyPack");
const validateImport = ontologyArrayValidator<ObjectTypeDefinition | InterfaceDefinition | LinkTypeDefinition | ActionTypeDefinition>(
  "ObjectTypeDefinition", "InterfaceDefinition", "LinkTypeDefinition", "ActionTypeDefinition",
);
const propertyTypes: PropertyDataType[] = ["uuid", "string", "integer", "decimal", "boolean", "date", "datetime", "json_object"];

interface LegacyType {
  object_id: string;
  identifier: string;
  name: string;
  revision: string;
}

function parseLegacy(value: unknown): LegacyType[] {
  if (!Array.isArray(value)) throw new Error("兼容目录格式无效");
  return value.map((item: unknown) => {
    if (!item || typeof item !== "object" || !("object_id" in item) || !("identifier" in item) ||
        !("name" in item) || !("revision" in item) || typeof item.object_id !== "string" ||
        typeof item.identifier !== "string" || typeof item.name !== "string" || typeof item.revision !== "string") {
      throw new Error("兼容记录字段无效");
    }
    return { object_id: item.object_id, identifier: item.identifier, name: item.name, revision: item.revision };
  });
}

function ImportDialog({ api, onClose, onImported }: Pick<ScreenProps, "api"> & {
  onClose: () => void; onImported: () => void;
}) {
  const [pack, setPack] = useState<OntologyPack>();
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const load = useMutation({
    mutationFn: async (file: File | null) => file
      ? checked(validatePack, JSON.parse(await file.text()))
      : api.read(`${ontologyPath}/packs/starter`, validatePack, new AbortController().signal),
    onSuccess: (document) => { setPack(document); setMapping({}); },
  });
  const importPack = useMutation({
    mutationFn: async (document: OntologyPack) => {
      const signal = new AbortController().signal;
      const source_mapping = Object.fromEntries(Object.entries(mapping).filter(([, id]) => id.trim()));
      await api.write(`${ontologyPath}/packs/import`, { pack: document, source_mapping },
        crypto.randomUUID(), validateImport, signal);
    },
    onSuccess: onImported,
  });
  const properties = pack && [
    ...pack.object_types.flatMap((item) => item.properties),
    ...pack.interfaces.flatMap((item) => item.required_fields),
  ];
  const sources = properties ? [...new Set(properties.map((field) => field.source_column.split(".", 1).join("")))] : [];
  return <GovernanceDialog title="导入行业本体包" onClose={onClose}>
    <label className="field"><span>OntologyPack 文件</span><input type="file" accept=".json,application/json"
      onChange={(event) => { const file = event.target.files?.[0]; if (file) load.mutate(file); }} /></label>
    <button className="button" type="button" onClick={() => load.mutate(null)} disabled={load.isPending}>
      载入库存异常处置 Starter Pack
    </button>
    {load.error && <ErrorPanel error={load.error} />}
    {pack && <form onSubmit={(event) => { event.preventDefault(); importPack.mutate(pack); }}>
      <h3>{pack.pack_id} · {pack.version}</h3>
      {sources.map((source) => <label className="field" key={source}><span>{source} 的目标数据源</span>
        <input value={mapping[source] ?? ""} placeholder="数据源 UUID"
          onChange={(event) => setMapping({ ...mapping, [source]: event.target.value })} />
      </label>)}
      {importPack.error && <ErrorPanel error={importPack.error} operation="write" />}
      <div className="form-actions"><button className="button primary" disabled={importPack.isPending}>校验并导入本体包</button></div>
    </form>}
  </GovernanceDialog>;
}

function TypeEditor({ current, api, context, interfaces, onClose, onSaved }: Pick<ScreenProps, "api" | "context"> & {
  current: ObjectTypeDefinition | undefined;
  interfaces: InterfaceDefinition[];
  onClose: () => void;
  onSaved: (value: ObjectTypeDefinition) => void;
}) {
  const [fieldType, setFieldType] = useState<PropertyDataType>("uuid");
  const save = useMutation({
    mutationFn: (body: ObjectTypeDefinition) => current
      ? api.patchVersioned(`${ontologyPath}/types/${current.object_type_id}`, body,
          crypto.randomUUID(), current.version, validateType, new AbortController().signal)
      : api.write(`${ontologyPath}/types`, body, crypto.randomUUID(), validateType, new AbortController().signal),
    onSuccess: onSaved,
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field: StrongTypedProperty = {
      field_name: String(form.get("field_name")), data_type: fieldType,
      unit: String(form.get("unit")).trim(), is_primary_key: form.has("is_primary_key"),
      is_temporal: form.has("is_temporal"), source_column: String(form.get("source_column")),
      sensitivity_level: form.get("sensitivity_level") as StrongTypedProperty["sensitivity_level"],
    };
    const otherProperties = current?.properties.filter((item) => item.field_name !== field.field_name) ?? [];
    save.mutate({
      environment_id: context.environment_id, organization_id: context.organization_id,
      object_type_id: current?.object_type_id ?? crypto.randomUUID(), mode: "StrongTyped", status: "Draft",
      code: current?.code ?? String(form.get("code")), name: current?.name ?? String(form.get("name")),
      revision: current?.revision ?? String(form.get("revision")), version: current?.version ?? "1",
      implements_interfaces: form.getAll("interfaces").map(String), properties: [field, ...otherProperties],
    });
  }
  return <GovernanceDialog title={current ? "新增强类型属性" : "创建强类型对象"} onClose={onClose}>
    <form onSubmit={submit}>
      {!current && <>
        <label className="field"><span>对象标识</span><input name="code" pattern="[A-Za-z0-9._:\-]+" required /></label>
        <label className="field"><span>名称</span><input name="name" maxLength={200} required /></label>
        <label className="field"><span>修订</span><input name="revision" maxLength={64} required /></label>
      </>}
      <label className="field"><span>字段名</span><input name="field_name" pattern="[a-z][a-z0-9_]*" required /></label>
      <label className="field"><span>数据类型</span><select value={fieldType}
        onChange={(event) => setFieldType(event.target.value as PropertyDataType)}>
        {propertyTypes.map((value) => <option key={value}>{value}</option>)}
      </select></label>
      <label className="field"><span>单位</span><input name="unit" maxLength={32} required /></label>
      <label className="field"><span>来源列</span><input name="source_column" placeholder="数据源别名.字段" required /></label>
      <label><input name="is_primary_key" type="checkbox" /> 主键</label>
      <label><input name="is_temporal" type="checkbox" /> 时态字段</label>
      <label className="field"><span>敏感分级</span><select name="sensitivity_level">
        <option>PUBLIC</option><option>ORG_SCOPED</option><option>CONFIDENTIAL</option>
      </select></label>
      <label className="field"><span>多态接口</span><select name="interfaces" multiple defaultValue={current?.implements_interfaces}>
        {interfaces.map((value) => <option value={value.code} key={value.interface_id}>{value.name}</option>)}
      </select></label>
      {save.error && <ErrorPanel error={save.error} operation="write" />}
      <div className="form-actions"><button className="button primary" disabled={save.isPending}>保存草稿</button></div>
    </form>
  </GovernanceDialog>;
}

export function StrongTypesPage(props: ScreenProps) {
  const { api, context, params } = props;
  const [selectedId, setSelectedId] = useState<string | null>(params.get("record"));
  const [showGraph, setShowGraph] = useState(true);
  const [dialog, setDialog] = useState<"import" | "edit" | "create" | null>(null);
  const client = useQueryClient();
  const key = resourceKey(context, "ontology-types");
  const types = useQuery({ queryKey: key, queryFn: ({ signal }) => readOntologyList(api, "types", validateType, signal) });
  const legacy = useQuery({ queryKey: resourceKey(context, "ontology-legacy"), queryFn: async ({ signal }) =>
    parseLegacy(await (await api.response(`${ontologyPath}/legacy-types`, signal)).json()),
  });
  const interfaces = useQuery({ queryKey: resourceKey(context, "ontology-interfaces"), queryFn: ({ signal }) =>
    readOntologyList(api, "interfaces", validateInterface, signal),
  });
  const links = useQuery({ queryKey: resourceKey(context, "ontology-links"), queryFn: ({ signal }) =>
    readOntologyList(api, "links", validateLink, signal),
  });
  const actions = useQuery({ queryKey: resourceKey(context, "ontology-actions"), queryFn: ({ signal }) =>
    readOntologyList(api, "action-types", validateAction, signal),
  });
  const exportPack = useMutation({ mutationFn: () => api.write(`${ontologyPath}/packs/export`, {}, crypto.randomUUID(),
    validatePack, new AbortController().signal), onSuccess: (pack) => downloadPack(pack, pack.pack_id), });
  const publish = useMutation({ mutationFn: (type: ObjectTypeDefinition) => api.writeVersioned(
    `${ontologyPath}/types/${type.object_type_id}/publish`, {}, crypto.randomUUID(), type.version,
    validateType, new AbortController().signal), onSuccess: () => client.invalidateQueries({ queryKey: key }), });
  const current = types.data?.find((item) => item.object_type_id === selectedId) ??
    (selectedId === null ? types.data?.[0] : undefined);
  const historical = legacy.data?.find((item) => item.object_id === selectedId);
  const refreshAndClose = () => {
    setDialog(null);
    void client.invalidateQueries({ queryKey: key });
    void client.invalidateQueries({ queryKey: resourceKey(context, "ontology-interfaces") });
    void client.invalidateQueries({ queryKey: resourceKey(context, "ontology-links") });
    void client.invalidateQueries({ queryKey: resourceKey(context, "ontology-actions") });
  };
  const error = types.error ?? legacy.error ?? interfaces.error;
  if (error) return <ErrorPanel error={error} />;
  if (!types.data || !legacy.data || !interfaces.data) return <StatusPanel state="loading" />;
  return <>
    {types.data.length > 0 && <section className="panel panel-pad" style={{ marginBottom: 16 }}>
      <div className="panel-head">
        <h2>本体对象与关系图谱</h2>
        <button type="button" className="button" onClick={() => setShowGraph((value) => !value)}>
          {showGraph ? "收起图谱" : "展开图谱"}
        </button>
      </div>
      {showGraph && <OntologyGraphView
        types={types.data}
        links={links.data ?? []}
        interfaces={interfaces.data}
        actions={actions.data ?? []}
        selectedId={current?.object_type_id ?? null}
        onSelect={(id) => setSelectedId(id)}
        linkError={links.error ?? actions.error}
      />}
    </section>}
    <div className="gov-split">
      <section className="panel">
        <div className="panel-head panel-pad" style={{ marginBottom: 0 }}>
          <h2>强类型本体对象与兼容目录</h2>
          <div className="actions">
            <button type="button" className="button" onClick={() => exportPack.mutate()} disabled={!types.data.length || exportPack.isPending}>导出 OntologyPack</button>
            <button type="button" className="button primary" onClick={() => setDialog("import")}>导入行业本体包</button>
            <button type="button" className="button" onClick={() => setDialog("create")}>创建对象</button>
          </div>
        </div>
        {exportPack.error && <ErrorPanel error={exportPack.error} />}
        {!types.data.length && !legacy.data.length && <GovernanceEmpty>当前范围没有本体对象。</GovernanceEmpty>}
        <div className="table-wrap"><table>
          <thead><tr><th>对象标识</th><th>名称</th><th>模式</th><th>多态接口</th><th>修订</th></tr></thead>
          <tbody>{types.data.map((item) => <tr key={item.object_type_id}>
            <td><button type="button" className="table-record" onClick={() => setSelectedId(item.object_type_id)}>{item.code}</button></td>
            <td>{item.name}</td><td><span className="pill green">StrongTyped</span></td>
            <td>{item.implements_interfaces.join(", ")}</td><td>{item.revision}</td>
          </tr>)}{legacy.data.map((item) => <tr key={item.object_id}>
            <td><button type="button" className="table-record" onClick={() => setSelectedId(item.object_id)}>{item.identifier}</button></td>
            <td>{item.name}</td><td><span className="pill amber">LegacyTextReadonly</span></td>
            <td>无（0142 只读兼容）</td><td>{item.revision}</td>
          </tr>)}</tbody>
        </table></div>
      </section>
      {historical && <aside className="panel panel-pad"><h2>{historical.name}</h2><p>0142 历史定义 · {historical.revision}</p></aside>}
      {current && <aside className="panel panel-pad">
        <div className="panel-head"><h2>{current.name} 属性规范</h2><span className="pill green">{current.revision}</span></div>
        <div className="table-wrap"><table>
          <thead><tr><th>字段名</th><th>数据类型</th><th>单位</th><th>主键</th><th>敏感分级</th><th>来源映射</th></tr></thead>
          <tbody>{current.properties.map((field) => <tr key={field.field_name}>
            <td><code>{field.field_name}</code></td><td>{field.data_type}</td><td>{field.unit}</td>
            <td>{field.is_primary_key ? "是" : "否"}</td>
            <td><span className={`pill ${field.sensitivity_level === "CONFIDENTIAL" ? "red" : "blue"}`}>{field.sensitivity_level}</span></td>
            <td><code>{field.source_column}</code></td>
          </tr>)}</tbody>
        </table></div>
        <div className="form-actions">
          <button type="button" className="button" onClick={() => setDialog("edit")} disabled={current.status !== "Draft"}>新增强类型属性</button>
          <button type="button" className="button" onClick={() => publish.mutate(current)} disabled={current.status !== "Draft" || publish.isPending}>校验结构与单位并发布</button>
        </div>
        {publish.error && <ErrorPanel error={publish.error} operation="write" />}
      </aside>}
    </div>
    {dialog === "import" && <ImportDialog api={api} onClose={() => setDialog(null)} onImported={refreshAndClose} />}
    {(dialog === "create" || dialog === "edit") && <TypeEditor {...props} current={dialog === "edit" ? current : undefined}
      interfaces={interfaces.data} onClose={() => setDialog(null)} onSaved={(result) => {
        setSelectedId(result.object_type_id); refreshAndClose();
      }} />}
  </>;
}

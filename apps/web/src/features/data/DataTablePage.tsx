import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  Facts,
  PageHead,
  Panel,
  SectionNav,
  type ScreenDefinition,
} from "../../components/screen";
import {
  getTable,
  idempotencyKey,
  listRecords,
  saveStructureCandidate,
} from "./api";
import { StateView, formatTime } from "./support";

const screen: ScreenDefinition = {
  screen_id: "N16",
  title: "数据表与记录",
  module: "数据接入",
  layout: "detail",
  fields: [],
  sections: [
    { id: "N15", label: "应用数据库", href: "#N15" },
    { id: "N01", label: "数据源", href: "#N01" },
    { id: "N04", label: "同步批次", href: "#N04" },
    { id: "N07", label: "指标与对象", href: "#N07" },
    { id: "N12", label: "依赖总览", href: "#N12" },
  ],
  primary_action: "保存结构候选",
  role: "授权员工",
};

function fieldDescriptions(
  fields: { name: string; type: string; required: boolean; description: string }[],
): string {
  return fields
    .map((field) => `${field.name}:${field.type}`)
    .join("\n");
}

export function DataTablePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const tableId = params.get("table");
  const [primaryKey, setPrimaryKey] = useState("");
  const [rowPolicy, setRowPolicy] = useState("");
  const [fieldText, setFieldText] = useState("");
  const table = useQuery({
    queryKey: resourceKey(context, "data-table", { tableId }),
    queryFn: ({ signal }) => getTable(api, tableId!, signal),
    enabled: tableId !== null,
  });
  const records = useQuery({
    queryKey: resourceKey(context, "data-table-records", { tableId }),
    queryFn: ({ signal }) => listRecords(api, tableId!, signal),
    enabled: tableId !== null,
  });
  const save = useMutation({
    mutationFn: () =>
      saveStructureCandidate(
        api,
        tableId!,
        {
          primary_key: primaryKey.trim(),
          row_policy: rowPolicy.trim(),
          field_definitions: fieldText,
        },
        idempotencyKey("data-structure-candidate"),
        new AbortController().signal,
      ),
  });
  if (tableId === null)
    return (
      <StateView pending={false} error={null} empty>
        {null}
      </StateView>
    );
  if (table.isLoading || records.isLoading)
    return <StateView pending error={null}>{null}</StateView>;
  if (table.error || records.error)
    return (
      <StateView pending={false} error={table.error ?? records.error}>
        {null}
      </StateView>
    );
  if (!table.data || !records.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const view = table.data;
  const effectivePrimary = primaryKey || view.primary_key;
  const effectivePolicy = rowPolicy || view.row_policy;
  const effectiveFields =
    fieldText || fieldDescriptions(view.fields);
  const page = records.data;
  return (
    <>
      <PageHead title={screen.title} back={{ id: "N15", label: "应用数据库" }} />
      <SectionNav items={screen.sections} currentId="N16" />
      <div className="studio-config-grid">
        <section className="panel panel-pad">
          <div className="panel-head">
            <h2>结构候选配置</h2>
            <span>范围与版本 · {view.version}</span>
          </div>
          <form
            id="studio-config-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (save.isPending) return;
              save.mutate();
            }}
          >
            <div className="form-grid">
              <label className="field">
                主键
                <input
                  name="primary_key"
                  value={effectivePrimary}
                  onChange={(event) => setPrimaryKey(event.target.value)}
                  required
                />
              </label>
              <label className="field full">
                字段说明记录编号
                <textarea
                  name="field_definitions"
                  rows={4}
                  value={effectiveFields}
                  onChange={(event) => setFieldText(event.target.value)}
                  required
                />
              </label>
              <label className="field full">
                行级访问条件
                <input
                  name="row_policy"
                  value={effectivePolicy}
                  onChange={(event) => setRowPolicy(event.target.value)}
                  required
                />
              </label>
            </div>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={save.isPending}>
                保存结构候选
              </button>
            </div>
            {save.error ? (
              <p className="error-message" role="alert">
                {save.error instanceof Error ? save.error.message : "保存结构候选失败"}
              </p>
            ) : null}
          </form>
        </section>
        <aside className="studio-context">
          <Panel title="资源信息">
            <Facts
              fields={{
                数据表: view.name,
                来源: view.source_name,
                负责人: view.owner_name,
                权限范围: view.scope,
                更新: formatTime(view.updated_at),
              }}
            />
          </Panel>
        </aside>
      </div>
      <section className="panel section-space">
        <div className="panel-head panel-pad">
          <h2>当前表记录</h2>
          <button
            type="button"
            className="button"
            onClick={() => navigate("/N15")}
          >
            返回应用数据库
          </button>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                {page.fields.map((field) => (
                  <th scope="col" key={field.name}>
                    {field.description || field.name}
                  </th>
                ))}
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((record) => (
                <tr key={record.record_id}>
                  {page.fields.map((field) => (
                    <td key={field.name}>{record.values[field.name] ?? "—"}</td>
                  ))}
                  <td>
                    <span className="pill blue">{record.status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

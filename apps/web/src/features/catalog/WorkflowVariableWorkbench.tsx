import { useRef, useState } from "react";
import type { ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type {
  ApplicationWorkflowView,
  WorkflowGraph,
  WorkflowVariable,
} from "@senly/contracts/catalog";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { Dialog } from "../../components/Dialog";
import { ErrorPanel } from "../../components/States";
import { PageHead } from "../../shell/ShellChrome";
import { getApplicationWorkflow, saveApplicationWorkflow } from "./api";

const scopes: Record<WorkflowVariable["scope"], string> = {
  INPUT: "输入变量",
  ENVIRONMENT: "环境变量",
  SESSION: "会话变量",
  SYSTEM: "系统变量",
};
const types: WorkflowVariable["type"][] = [
  "string",
  "integer",
  "number",
  "boolean",
  "object",
  "array",
  "array[string]",
  "secret",
  "llm",
];

function defaultText(item?: WorkflowVariable) {
  const value = item?.default_value;
  if (value === undefined) return "";
  return typeof value === "string" ? value : JSON.stringify(value);
}

function VariableForm({
  item,
  disabled,
  status,
  onSave,
}: {
  item?: WorkflowVariable | undefined;
  disabled: boolean;
  status: string;
  onSave: (fields: FormData) => void;
}) {
  const [scope, setScope] = useState(item?.scope ?? "INPUT");
  const [type, setType] = useState(item?.type ?? "string");
  const secret = type === "secret";
  return (
    <form
      id="platform-variable-form"
      onSubmit={(event) => {
        event.preventDefault();
        onSave(new FormData(event.currentTarget));
      }}
    >
      <div className="form-grid">
        <label className="field">
          变量名称
          <input
            aria-label="变量名称"
            name="name"
            defaultValue={item?.name ?? ""}
            placeholder="例如 report_date"
            pattern="[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*"
            maxLength={64}
            disabled={disabled}
            required
          />
        </label>
        <label className="field">
          作用域
          <select
            name="scope"
            value={scope}
            disabled={disabled}
            onChange={(event) => {
              const next = event.target.value as WorkflowVariable["scope"];
              setScope(next);
              if (next !== "ENVIRONMENT" && (secret || type === "llm"))
                setType("string");
            }}
          >
            {(["INPUT", "ENVIRONMENT", "SESSION"] as const).map((key) => (
              <option key={key} value={key}>
                {scopes[key]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          类型
          <select
            name="type"
            value={type}
            disabled={disabled}
            onChange={(event) =>
              setType(event.target.value as WorkflowVariable["type"])
            }
          >
            {types.map((value) => (
              <option
                key={value}
                disabled={
                  scope !== "ENVIRONMENT" &&
                  (value === "secret" || value === "llm")
                }
              >
                {value}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          是否必填
          <select
            name="required"
            defaultValue={item?.required ? "true" : "false"}
            disabled={disabled}
          >
            <option value="false">否</option>
            <option value="true">是</option>
          </select>
        </label>
        <label className="field">
          默认值
          <textarea
            aria-label="默认值"
            name="initial"
            rows={3}
            defaultValue={defaultText(item)}
            disabled={disabled || secret}
            placeholder="对象和数组填写 JSON；secret 留空"
          />
        </label>
        <label className="field">
          凭证引用
          <input
            name="credential"
            defaultValue={item?.credential_ref ?? ""}
            required={secret}
            disabled={disabled || !secret}
            maxLength={200}
            placeholder="secret 类型只填写登记引用"
          />
        </label>
        <label className="field">
          用途
          <input
            aria-label="用途"
            name="purpose"
            defaultValue={item?.purpose ?? ""}
            required
            disabled={disabled}
            maxLength={1000}
          />
        </label>
      </div>
      <div className="form-actions">
        <button type="submit" className="button primary" disabled={disabled}>
          保存变量
        </button>
        <span id="platform-variable-status" role="status">
          {status}
        </span>
      </div>
    </form>
  );
}

function readForm(fields: FormData): WorkflowVariable {
  const type = String(fields.get("type")) as WorkflowVariable["type"];
  const initial = fields.get("initial");
  const variable: WorkflowVariable = {
    name: String(fields.get("name")).trim(),
    scope: String(fields.get("scope")) as WorkflowVariable["scope"],
    type,
    required: fields.get("required") === "true",
    purpose: String(fields.get("purpose")).trim(),
  };
  if (type === "secret")
    variable.credential_ref = String(fields.get("credential")).trim();
  else if (typeof initial === "string" && initial !== "") {
    variable.default_value =
      type === "string" || type === "llm" ? initial : JSON.parse(initial);
  }
  return variable;
}

export default function WorkflowVariableWorkbench({
  screen,
  current,
  projectId,
  editable,
  route,
  navigationBar,
}: {
  screen: ScreenProps;
  current: ApplicationWorkflowView;
  projectId: string;
  editable: boolean;
  route: (screen: string) => string;
  navigationBar: ReactNode;
}) {
  const { api, context, navigation } = screen;
  const client = useQueryClient();
  const [editing, setEditing] = useState<WorkflowVariable>();
  const [removing, setRemoving] = useState<WorkflowVariable>();
  const [formVersion, setFormVersion] = useState(0);
  const command = useRef<{ key: string; body: string }>(null);
  const graph: WorkflowGraph = current.workflow ?? { nodes: [], edges: [] };
  const variables = (graph.variables ?? []).filter(
    (item) => item.scope !== "SYSTEM",
  );
  const recordedVariables = [...variables, ...current.system_variables];
  const save = useMutation({
    mutationFn: async (
      change: { fields: FormData } | { remove: WorkflowVariable },
    ) => {
      const original = "remove" in change ? change.remove : editing;
      const index = original
        ? variables.findIndex(
            (item) =>
              item.scope === original.scope && item.name === original.name,
          )
        : -1;
      const updated = [...variables];
      if ("remove" in change) {
        if (index < 0) throw new Error("变量版本已变化，请重新读取");
        updated.splice(index, 1);
      } else {
        const variable = readForm(change.fields);
        if (index < 0) updated.push(variable);
        else updated[index] = variable;
      }
      const draft = { ...graph, mode: current.mode, variables: updated };
      const body = JSON.stringify([current.application_revision, draft]);
      if (command.current?.body !== body)
        command.current = { body, key: crypto.randomUUID() };
      const signal = new AbortController().signal;
      await saveApplicationWorkflow(
        api,
        current.application_id,
        draft,
        command.current.key,
        current.application_revision,
        signal,
      );
      return getApplicationWorkflow(api, current.application_id, signal);
    },
    onSuccess: (saved) => {
      command.current = null;
      setEditing(undefined);
      setRemoving(undefined);
      setFormVersion((version) => version + 1);
      client.setQueryData(
        resourceKey(context, "application-workflow", saved.application_id),
        saved,
      );
      void client.invalidateQueries({
        queryKey: resourceKey(context, "project-configuration", projectId),
      });
    },
  });
  const disabled = !editable || save.isPending;
  return (
    <>
      <PageHead
        title="变量与作用域"
        breadcrumb={navigation?.breadcrumb ?? []}
        actions={
          <Link className="button" to={route("F11")}>
            导出应用包
          </Link>
        }
      />
      {navigationBar}
      <div className="studio-config-grid section-space">
        <section className="panel panel-pad">
          <h2>新增或修改变量</h2>
          <div id="platform-variable-editor">
            <VariableForm
              key={formVersion}
              item={editing}
              disabled={disabled}
              status={save.isSuccess ? "变量已保存至当前流程" : ""}
              onSave={(fields) => save.mutate({ fields })}
            />
          </div>
          {removing === undefined && save.isError && (
            <ErrorPanel error={save.error} />
          )}
        </section>
        <section className="panel panel-pad">
          <h2>作用域规则</h2>
          <p>
            输入变量随每次任务传入。会话变量限定在当前会话。环境变量由发布环境绑定。系统变量由服务端身份上下文提供。
          </p>
          <p>凭证只保存引用。变量变更后，需重新进行发布核查和签核。</p>
        </section>
      </div>
      <section className="panel section-space">
        <div className="table-wrap">
          <table aria-label="变量记录">
            <thead>
              <tr>
                <th>名称</th>
                <th>作用域</th>
                <th>类型</th>
                <th>默认值 / 引用</th>
                <th>必填</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {recordedVariables.map((item) => (
                <tr key={`${item.scope}/${item.name}`}>
                  <td>
                    <code>
                      {item.scope === "SYSTEM" ? `sys.${item.name}` : item.name}
                    </code>
                  </td>
                  <td>{scopes[item.scope]}</td>
                  <td>{item.type}</td>
                  <td>
                    {item.type === "secret"
                      ? `引用 ${item.credential_ref}`
                      : item.scope === "SYSTEM"
                        ? "运行时取值"
                        : defaultText(item)}
                  </td>
                  <td>{item.required ? "是" : "否"}</td>
                  <td>
                    {item.scope === "SYSTEM" ? (
                      <span className="pill">只读</span>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="text-button"
                          disabled={disabled}
                          onClick={() => {
                            save.reset();
                            setEditing(item);
                            setFormVersion((version) => version + 1);
                            document
                              .getElementById("platform-variable-editor")
                              ?.scrollIntoView({ block: "center" });
                          }}
                        >
                          编辑
                        </button>
                        <button
                          type="button"
                          className="text-button"
                          disabled={disabled}
                          onClick={() => {
                            save.reset();
                            setRemoving(item);
                          }}
                        >
                          移除
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section
        className="panel panel-pad section-space"
        aria-label="运行边界与配置版本"
      >
        <h2>运行边界与配置版本</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>配置</th>
                <th>值 / 约束</th>
                <th>记录</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>流程文档</td>
                <td>
                  <code>{current.workflow_revision_ref ?? "尚未保存"}</code>
                </td>
                <td>应用草稿修订 {current.application_revision}</td>
              </tr>
              <tr>
                <td>业务幂等键</td>
                <td>原请求与业务对象</td>
                <td>重提回读同一记录，步骤尝试沿用原请求</td>
              </tr>
              <tr>
                <td>环境与凭证</td>
                <td>
                  <code>{context.environment_id}</code> · 企业凭证引用
                </td>
                <td>凭证变量只保存登记引用</td>
              </tr>
              <tr>
                <td>人工输入</td>
                <td>产物版本、接收人及有效期</td>
                <td>人工决定关联原运行与等待</td>
              </tr>
              <tr>
                <td>追踪字段</td>
                <td>Run → Node → Tool Call → Attempt</td>
                <td>运行结果、节点结果及人工等待独立记录</td>
              </tr>
              <tr>
                <td>敏感内容</td>
                <td>按当前组织和用途授权</td>
                <td>读取原记录时复验权限</td>
              </tr>
            </tbody>
          </table>
        </div>
        <Link className="button" to={route("F10")}>
          查看运行与人工记录
        </Link>
      </section>
      {removing && (
        <Dialog
          title="移除变量"
          close={() => setRemoving(undefined)}
          closeDisabled={save.isPending}
        >
          <p>移除 {removing.name} 后，引用该变量的流程需要重新核查。</p>
          <button
            type="button"
            className="button danger"
            disabled={disabled}
            onClick={() => save.mutate({ remove: removing })}
          >
            确认移除
          </button>
          {save.isError && <ErrorPanel error={save.error} />}
        </Dialog>
      )}
    </>
  );
}

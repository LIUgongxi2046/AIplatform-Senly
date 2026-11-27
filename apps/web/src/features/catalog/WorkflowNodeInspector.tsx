import type { FormEvent } from "react";
import type { ModelView } from "@senly/contracts/capabilities";
import type {
  WorkflowEdge,
  WorkflowGraph,
  WorkflowNode,
} from "@senly/contracts/catalog";
import type { ToolView } from "../tooling/api";
import { WorkflowCodeField } from "./WorkflowCodeField";
import type { PrototypeEditors } from "./workflow-diagram";
import { workflowNodes } from "./workflow-nodes";

function parameterText(value: unknown) {
  if (typeof value === "string") return value;
  return value === undefined ? "" : JSON.stringify(value);
}

export default function WorkflowNodeInspector({
  node,
  graph,
  editable,
  editors,
  models,
  tools,
  apply,
  addConnection,
  removeConnection,
  copy,
  remove,
}: {
  node: WorkflowNode | undefined;
  graph: WorkflowGraph;
  editable: boolean;
  editors: PrototypeEditors | undefined;
  models?: ModelView[];
  tools?: ToolView[];
  apply: (node: WorkflowNode) => void;
  addConnection: (source: string, target: string, condition: string) => void;
  removeConnection: (edge: WorkflowEdge) => void;
  copy: (node: WorkflowNode) => void;
  remove: (node: WorkflowNode) => void;
}) {
  if (!node)
    return (
      <aside className="node-inspector" aria-label="节点配置">
        <div className="panel-head">
          <h2>节点配置</h2>
        </div>
        <p className="muted">选择画布中的节点查看配置。</p>
      </aside>
    );
  const details = workflowNodes.find(([kind]) => kind === node.kind);
  if (!details) throw new Error("节点类型未登记");
  const configuration = node.configuration ?? {};
  const fields = [
    ...new Set([
      ...details[3].split("|"),
      ...Object.keys(configuration).filter((key) => key !== "categories"),
    ]),
  ];
  const otherNodes = graph.nodes.filter((item) => item.id !== node.id);
  const children = new Set([node.id]);
  for (let size = 0; size !== children.size; ) {
    size = children.size;
    for (const item of graph.nodes)
      if (item.parent_id && children.has(item.parent_id)) children.add(item.id);
  }
  const containers = otherNodes.filter(
    (item) =>
      ["loop", "iteration"].includes(item.kind) && !children.has(item.id),
  );
  const downstream = graph.edges.filter((edge) => edge.source_id === node.id);
  const categories =
    node.kind === "question-classifier" ? configuration.categories : undefined;
  const textFor = (field: string) =>
    field === "分类" && Array.isArray(categories)
      ? categories.map(parameterText).join(", ")
      : parameterText(configuration[field]);

  function submit(event: FormEvent<HTMLFormElement>, current: WorkflowNode) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const updated = { ...configuration };
    for (const field of fields) {
      const value = String(data.get("parameter-" + field));
      if (value === textFor(field)) continue;
      if (field === "分类" && current.kind === "question-classifier") {
        updated.categories = value
          .split(/[,，]/)
          .map((item) => item.trim())
          .filter(Boolean);
      } else if (value) {
        updated[field] = value;
      } else delete updated[field];
    }
    apply({
      ...current,
      title: String(data.get("title")).trim(),
      configuration: updated,
      parent_id: String(data.get("parent")) || null,
      failure_route:
        data.get("failure") === "ERROR_EDGE" ? "ERROR_EDGE" : "STOP",
      timeout_seconds: Number(data.get("timeout")),
      ...(data.has("iterations")
        ? { max_iterations: Number(data.get("iterations")) }
        : {}),
      ...(data.has("concurrency")
        ? { concurrency: Number(data.get("concurrency")) }
        : {}),
    });
  }

  return (
    <aside className="node-inspector" aria-label="节点配置">
      <div className="panel-head">
        <h2>节点配置</h2>
        <div className="actions">
          <button
            className="button"
            type="button"
            disabled={!editable}
            onClick={() => copy(node)}
          >
            复制
          </button>
          <button
            className="button"
            type="button"
            disabled={!editable || children.size > 1}
            onClick={() => remove(node)}
          >
            删除
          </button>
        </div>
      </div>
      <div id="wf-inspector">
        <div className="node-kind">
          {details[1]}
          <code>{node.kind}</code>
        </div>
        <form id="wf-node-config" onSubmit={(event) => submit(event, node)}>
          <label className="field">
            <span>节点名称</span>
            <input
              name="title"
              defaultValue={node.title}
              required
              maxLength={200}
              disabled={!editable}
            />
          </label>
          {fields.map((field) => {
            const currentVal = textFor(field);
            if (field === "代码") {
              return (
                <WorkflowCodeField
                  key={field + ":" + currentVal}
                  initial={currentVal}
                  editable={editable}
                  editors={editors}
                />
              );
            }
            if (
              node.kind === "llm" &&
              field === "模型" &&
              models &&
              models.length > 0
            ) {
              const enabledModels = models.filter(
                (item) => item.status === "Enabled",
              );
              const modelOptions = enabledModels.length ? enabledModels : models;
              const optionValues = new Set(
                modelOptions.map((m) => `${m.model_id}@${m.revision}`),
              );
              return (
                <label className="field" key={field}>
                  <span>{field}</span>
                  <select
                    name="parameter-模型"
                    defaultValue={currentVal}
                    disabled={!editable}
                  >
                    <option value="">选择已启用模型</option>
                    {currentVal && !optionValues.has(currentVal) && (
                      <option value={currentVal}>{currentVal}</option>
                    )}
                    {modelOptions.map((m) => {
                      const val = `${m.model_id}@${m.revision}`;
                      return (
                        <option key={val} value={val}>
                          {m.name} ({m.definition.provider} ·{" "}
                          {m.definition.model_version} · r{m.revision})
                        </option>
                      );
                    })}
                  </select>
                </label>
              );
            }
            if (
              node.kind === "tool" &&
              field === "工具" &&
              tools &&
              tools.length > 0
            ) {
              const readTools = tools.filter((item) => item.mode === "Read");
              const toolOptions = readTools.length ? readTools : tools;
              const toolValues = new Set(toolOptions.map((t) => t.tool_id));
              return (
                <label className="field" key={field}>
                  <span>{field}</span>
                  <select
                    name="parameter-工具"
                    defaultValue={currentVal}
                    disabled={!editable}
                  >
                    <option value="">选择只读工具</option>
                    {currentVal && !toolValues.has(currentVal) && (
                      <option value={currentVal}>{currentVal}</option>
                    )}
                    {toolOptions.map((t) => (
                      <option key={t.tool_id} value={t.tool_id}>
                        {t.name} ({t.tool_id} · {t.status_label})
                      </option>
                    ))}
                  </select>
                </label>
              );
            }
            const placeholder =
              node.kind === "agent-v2" && field === "Skills"
                ? "Skill 编号@修订，可用逗号分隔"
                : node.kind === "tool" && field === "参数"
                  ? '{"query":"{{llm_node.text}}","tag":"m2-workflow"}'
                  : node.kind === "end" && field === "输出变量"
                    ? "llm_answer={{llm_node.text}},tool_echo={{tool_node.output}},tool_call_id={{tool_node.call_id}}"
                    : undefined;
            return (
              <label className="field" key={field}>
                <span>{field}</span>
                {/模板|System|表单|请求体|结构|参数|输出变量/.test(field) ||
                currentVal.length > 70 ? (
                  <textarea
                    name={"parameter-" + field}
                    rows={4}
                    defaultValue={currentVal}
                    placeholder={placeholder}
                    disabled={!editable}
                  />
                ) : (
                  <input
                    name={"parameter-" + field}
                    defaultValue={currentVal}
                    placeholder={placeholder}
                    disabled={!editable}
                  />
                )}
              </label>
            );
          })}
          {node.kind === "loop" && (
            <label className="field">
              <span>最大次数</span>
              <input
                name="iterations"
                type="number"
                min={1}
                max={100}
                defaultValue={node.max_iterations}
                required
                disabled={!editable}
              />
            </label>
          )}
          {node.kind === "iteration" && (
            <label className="field">
              <span>并发数量</span>
              <input
                name="concurrency"
                type="number"
                min={1}
                max={20}
                defaultValue={node.concurrency}
                required
                disabled={!editable}
              />
            </label>
          )}
          <details open>
            <summary>错误处理与重试</summary>
            <label className="field">
              <span>处理方式</span>
              <select
                name="failure"
                defaultValue={node.failure_route ?? "STOP"}
                disabled={!editable}
              >
                <option value="STOP">终止运行</option>
                <option value="ERROR_EDGE">进入异常分支</option>
                <option disabled>返回默认值</option>
              </select>
            </label>
            <label className="field">
              <span>重试次数</span>
              <input type="number" value={0} disabled />
            </label>
            <label className="field">
              <span>超时秒数</span>
              <input
                name="timeout"
                type="number"
                min={1}
                defaultValue={node.timeout_seconds ?? 30}
                required
                disabled={!editable}
              />
            </label>
            <label className="field">
              <span>默认输出</span>
              <textarea disabled />
            </label>
          </details>
          <label className="field">
            <span>所属循环或迭代</span>
            <select
              name="parent"
              defaultValue={node.parent_id ?? ""}
              disabled={!editable}
            >
              <option value="">主流程</option>
              {containers.map((item) => (
                <option value={item.id} key={item.id}>
                  {item.title}
                </option>
              ))}
            </select>
          </label>
          <button className="button primary" type="submit" disabled={!editable}>
            应用配置
          </button>
        </form>
        <h3>下游连接</h3>
        {downstream.map((edge) => (
          <div className="studio-row" key={edge.id}>
            <span>
              {edge.condition} →{" "}
              {graph.nodes.find((item) => item.id === edge.target_id)?.title}
            </span>
            <button
              className="text-button"
              type="button"
              disabled={!editable}
              onClick={() => removeConnection(edge)}
            >
              移除
            </button>
          </div>
        ))}
        <form
          id="wf-connect-form"
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            addConnection(
              node.id,
              String(data.get("target")),
              String(data.get("condition")).trim(),
            );
          }}
        >
          <label className="field">
            <span>目标节点</span>
            <select
              name="target"
              disabled={!editable || !otherNodes.length}
              required
            >
              {otherNodes.map((item) => (
                <option value={item.id} key={item.id}>
                  {item.title}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>分支条件</span>
            <input
              name="condition"
              defaultValue="完成"
              required
              disabled={!editable}
              maxLength={200}
            />
          </label>
          <button
            className="button"
            type="submit"
            disabled={!editable || !otherNodes.length}
          >
            添加连接
          </button>
        </form>
      </div>
    </aside>
  );
}

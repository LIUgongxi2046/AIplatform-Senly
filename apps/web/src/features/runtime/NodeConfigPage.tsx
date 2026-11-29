import { useState } from "react";
import { getTechnical, listRuns } from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ActionLink,
  DetailScreen,
  Panel,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { formatMoment, useLoad } from "./common";
import { screenDefinition } from "./screens-data";

export default function NodeConfigPage({ api, params }: ScreenProps) {
  const screen = screenDefinition("F03");
  const [selected, setSelected] = useState(params.get("run") ?? "");
  const project = params.get("project");
  const application = params.get("application");
  const runs = useLoad((signal) => listRuns(api, signal, {
    limit: 50, project_id: project, application_id: application,
  }), [api, project, application]);
  const firstRun = runs.status === "ready" ? runs.data.items[0]?.run_id ?? "" : "";
  const run_id = selected || firstRun;
  const technical = useLoad(
    (signal) => (run_id ? getTechnical(api, run_id, signal) : Promise.resolve(null)),
    [api, run_id],
  );

  if (runs.status === "loading") return <StatusPanel state="loading" />;
  if (runs.status === "error") return <ErrorPanel error={runs.error} onRead={runs.reload} />;
  if (runs.data.items.length === 0)
    return (
      <StatusPanel state="empty">
        <p>当前范围没有可用于读取节点配置的发布记录。</p>
      </StatusPanel>
    );
  if (technical.status === "loading") return <StatusPanel state="loading" />;
  if (technical.status === "error") return <ErrorPanel error={technical.error} onRead={technical.reload} />;
  if (technical.status === "ready" && technical.data === null)
    return <ErrorPanel error={new Error("缺少运行编号")} />;
  const view = technical.data!;
  const nodes = Array.isArray(view.admission.nodes) ? view.admission.nodes : [];

  return (
    <>
      <DetailScreen
        screen={screen}
        actions={
          <>
            <ActionLink href="#F02" label="流程编排" kind="button" />
            <ActionLink
              href={`#R09?run=${encodeURIComponent(run_id)}`}
              label="查看运行输入输出"
              kind="button"
            />
          </>
        }
        fields={[
          { name: "节点数量", value: String(nodes.length) },
          {
            name: "发布版本",
            value: String(view.admission.completion_rule_ref ?? "未登记"),
          },
          { name: "项目", value: String(view.admission.project_id ?? "全部项目") },
          { name: "当前运行", value: run_id },
          { name: "更新时点", value: formatMoment(view.as_of) },
          { name: "配置状态", value: "只读 · 发布版本来自原 Run 准入记录" },
        ]}
        related={[
          { id: "F02", label: "流程编排", href: "#F02" },
          { id: "F10", label: "流程运行记录", href: "#F10" },
          { id: "F08", label: "流程触发器", href: "#F08" },
        ]}
      />
      <div className="section-space">
        <Panel title="节点配置">
          <ul className="insight-list">
            {nodes.map((item) => {
              const node = item as Record<string, unknown>;
              return (
                <li key={String(node.node_key)} className="insight-row">
                  <div>
                    <strong>{String(node.node_key)}</strong>
                    <p>
                      队列 {String(node.queue ?? "未登记")} · 依赖{" "}
                      {Array.isArray(node.dependencies) && node.dependencies.length > 0
                        ? node.dependencies.join("、")
                        : "无"}
                    </p>
                  </div>
                  <span>{node.complete_when_wait_resolved ? "等待解除可完成" : "标准步骤"}</span>
                </li>
              );
            })}
          </ul>
        </Panel>
        <label className="field" htmlFor="node-run-select">
          当前运行
          <select
            id="node-run-select"
            value={run_id}
            onChange={(event) => setSelected(event.target.value)}
          >
            {runs.data.items.map((item) => (
              <option key={item.run_id} value={item.run_id}>
                {item.run_id}
              </option>
            ))}
          </select>
        </label>
      </div>
    </>
  );
}

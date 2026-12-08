import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { LineageEdge } from "@senly/contracts/governance-upgrade-v1.8.0";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { loadWorkflowEditor, type DiagramEdge, type WorkflowDiagram } from "../catalog/workflow-diagram";
import { ontologyArrayValidator, ontologyPath, ontologyValidator, readOntologyList } from "./governance-api";
import { GovernanceDialog, GovernanceEmpty } from "./governance-shared";
import "../../../../../design/ui/new/Senly_AIplatform_v10/assets/vendor/editors.css";
import "./lineage.css";

const validateEdge = ontologyValidator<LineageEdge>("LineageEdge");
const validateEdges = ontologyArrayValidator<LineageEdge>("LineageEdge");
const columns = ["0 · 数据源", "1 · 数据产品", "2 · 强类型本体", "3 · AI 插件包", "4 · 上线应用"];
const columnByKind = {
  SOURCE: 0, PRODUCT: 1, ONTOLOGY: 2, RULE: 2, PLUGIN: 3, SKILL: 3, WORKFLOW: 4, APPLICATION: 4,
} as const;

interface LineageNode {
  id: string;
  key: string;
  kind: keyof typeof columnByKind;
  revision: string;
  blocked: boolean;
}

function nodesFor(edges: LineageEdge[]) {
  const nodes = new Map<string, LineageNode>();
  for (const edge of edges) {
    const ancestor = `${edge.upstream_kind}:${edge.upstream_id}`;
    const consumer = `${edge.downstream_kind}:${edge.downstream_id}`;
    if (!nodes.has(ancestor)) nodes.set(ancestor, {
      key: ancestor, id: edge.upstream_id, kind: edge.upstream_kind, revision: edge.upstream_revision, blocked: false,
    });
    const prior = nodes.get(consumer);
    nodes.set(consumer, {
      key: consumer, id: edge.downstream_id, kind: edge.downstream_kind, revision: edge.downstream_revision,
      blocked: Boolean(prior?.blocked) || edge.revalidation_state === "REVALIDATION_REQUIRED",
    });
  }
  return [...nodes.values()];
}

function LineageCanvas({ edges, onSelect }: { edges: LineageEdge[]; onSelect: (id: string) => void }) {
  const element = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    const canvas = element.current;
    if (!canvas) return;
    let disposed = false;
    let diagram: WorkflowDiagram<Pick<LineageNode, "kind" | "blocked">> | undefined;
    const positions: [number, number, number, number, number] = [0, 0, 0, 0, 0];
    const nodes = nodesFor(edges).map((node) => {
      const column = columnByKind[node.kind];
      return {
        id: node.key, type: "rect" as const, x: column * 190 + 95, y: positions[column]++ * 96 + 48,
        text: `${node.kind} ${node.id.slice(0, 8)}\n${node.revision}\n${node.blocked ? "REVALIDATION_REQUIRED" : "依赖有效"}`,
        properties: { kind: node.kind, blocked: node.blocked },
      };
    });
    canvas.style.height = `${Math.max(100, Math.max(...positions) * 96)}px`;
    const links: DiagramEdge[] = edges.map((edge) => ({
      id: edge.edge_id, type: "polyline",
      sourceNodeId: `${edge.upstream_kind}:${edge.upstream_id}`,
      targetNodeId: `${edge.downstream_kind}:${edge.downstream_id}`,
    }));
    void loadWorkflowEditor().then((editor) => {
      if (disposed) return;
      diagram = editor.diagram(canvas, { nodes, edges: links }, (node) => onSelect(node.id), () => undefined);
      diagram.graph.updateEditConfig({ isSilentMode: true });
    }).catch((failure: unknown) => { if (!disposed) setError(failure); });
    return () => { disposed = true; diagram?.destroy(); };
  }, [edges, onSelect]);
  return <div className="gov-lineage-viewport" role="region" aria-label="血缘依赖画布">
    <div className="gov-lineage-headers">
      {columns.map((title) => <div className="gov-lineage-col-title" key={title}>{title}</div>)}
    </div>
    {error !== null && <ErrorPanel error={error} />}
    <div ref={element} className="gov-lineage-graph" />
  </div>;
}

export function LineagePage({ api, context, workbench }: ScreenProps) {
  const [selected, selectNode] = useState<string | undefined>();
  const [showImpact, setShowImpact] = useState(false);
  const [reviewEdge, setReviewEdge] = useState<LineageEdge | null>(null);
  const client = useQueryClient();
  const queryKey = resourceKey(context, "ontology-lineage");
  const lineage = useQuery({ queryKey, queryFn: ({ signal }) =>
    readOntologyList(api, "lineage", validateEdge, signal), });
  const impact = useMutation({
    mutationFn: async ({ node, revision }: { node: LineageNode; revision: string }) => {
      return api.write(`${ontologyPath}/lineage/impact`, {
        resource_id: node.id, revision, kind: node.kind,
      }, crypto.randomUUID(), validateEdges, new AbortController().signal);
    },
    onSuccess: () => { setShowImpact(false); return client.invalidateQueries({ queryKey }); },
  });
  const revalidation = useMutation({
    mutationFn: ({ edge, revision, evaluation }: { edge: LineageEdge; revision: string; evaluation: string }) =>
      api.write(`${ontologyPath}/lineage/${edge.edge_id}/revalidate`, {
        upstream_revision: edge.upstream_revision, downstream_revision: revision, evaluation_id: evaluation,
      }, crypto.randomUUID(), validateEdge, new AbortController().signal),
    onSuccess: () => { setReviewEdge(null); return client.invalidateQueries({ queryKey }); },
  });
  if (lineage.error) return <ErrorPanel error={lineage.error} />;
  if (!lineage.data) return <StatusPanel state="loading" />;
  const nodes = nodesFor(lineage.data);
  const current = nodes.find((node) => node.key === selected) ?? nodes[0];
  const blocked = nodes.filter((node) => node.blocked);
  const adjacent = lineage.data.filter((edge) => edge.upstream_id === current?.id || edge.downstream_id === current?.id);
  const canMark = current && lineage.data.some((edge) =>
    edge.upstream_id === current.id && edge.upstream_kind === current.kind);
  return <section className="panel panel-pad">
    <div className="panel-head"><h2>全链路血缘与变更阻断画布（LogicFlow 拓扑）</h2>
      <div className="actions">
        <button type="button" className="button" onClick={() => void lineage.refetch()} disabled={lineage.isFetching}>重新读取血缘</button>
        <button type="button" className="button danger" onClick={() => setShowImpact(true)} disabled={!canMark}>登记上游破坏性变更</button>
      </div>
    </div>
    {nodes.length ? <LineageCanvas edges={lineage.data} onSelect={selectNode} /> : <GovernanceEmpty>当前范围没有血缘关系。</GovernanceEmpty>}
    {current && <div className="section-space gov-split">
      <div className="gov-item-card">
        <strong>选中节点</strong>
        <select aria-label="血缘节点" value={current.key} onChange={(event) => selectNode(event.target.value)}>
          {nodes.map((node) => <option value={node.key} key={node.key}>{node.kind} · {node.id}</option>)}
        </select>
        <span className="caption">修订 {current.revision} · {adjacent.length} 条直接依赖</span>
      </div>
      <div className="gov-item-card"><strong>影响阻断门禁状态</strong>
        {blocked.length ? <ul>{blocked.map((node) => <li key={node.key}>
          <button className="table-record" type="button" onClick={() => selectNode(node.key)}>{node.kind} · {node.id}</button>
          <span className="pill red">REVALIDATION_REQUIRED</span>
        </li>)}</ul> : <span className="caption">当前没有等待复验的变更。</span>}
        {adjacent.filter(edge => edge.downstream_id === current.id
          && edge.downstream_kind === "APPLICATION"
          && edge.revalidation_state === "REVALIDATION_REQUIRED"
          && workbench === "governance").map(edge =>
          <button type="button" key={edge.edge_id} className="button"
            onClick={() => { revalidation.reset(); setReviewEdge(edge); }}>
            复验 {edge.upstream_kind} · {edge.upstream_id}
          </button>)}
      </div>
    </div>}
    {showImpact && current && <GovernanceDialog title="登记上游破坏性变更" onClose={() => setShowImpact(false)}>
      <form onSubmit={(event) => {
        event.preventDefault();
        const version = new FormData(event.currentTarget).get("revision");
        if (typeof version === "string" && version.trim()) impact.mutate({ node: current, revision: version.trim() });
      }}>
        <p>{current.kind} · {current.id} · 当前修订 {current.revision}</p>
        <label className="field"><span>变更修订</span><input name="revision" required maxLength={64} /></label>
        {impact.error && <ErrorPanel error={impact.error} operation="write" />}
        <div className="form-actions"><button type="submit" className="button danger" disabled={impact.isPending}>登记并阻断下游</button></div>
      </form>
    </GovernanceDialog>}
    {reviewEdge && <GovernanceDialog title="复验应用依赖" onClose={() => setReviewEdge(null)}>
      <form onSubmit={event => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        revalidation.mutate({
          edge: reviewEdge, revision: String(form.get("revision")),
          evaluation: String(form.get("evaluation")).trim(),
        });
      }}>
        <p>上游修订 {reviewEdge.upstream_revision}</p>
        <label className="field"><span>已评估应用修订</span><input name="revision" required pattern="[1-9][0-9]*" /></label>
        <label className="field"><span>评估编号</span><input name="evaluation" required /></label>
        {revalidation.error && <ErrorPanel error={revalidation.error} operation="write" />}
        <div className="form-actions">
          <button type="submit" className="button primary" disabled={revalidation.isPending}>核验并解除阻断</button>
        </div>
      </form>
    </GovernanceDialog>}
  </section>;
}

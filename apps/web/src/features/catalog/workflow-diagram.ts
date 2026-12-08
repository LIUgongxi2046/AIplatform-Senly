import type { WorkflowGraph, WorkflowNode } from "@senly/contracts/catalog";
import editorScript from "../../../../../design/ui/new/Senly_AIplatform_v10/assets/vendor/editors.js?url";

interface DiagramText {
  value: string;
}

type WorkflowProperties = { workflow: WorkflowNode };

export interface DiagramNode<Properties = WorkflowProperties> {
  id: string;
  type: "rect" | "diamond";
  x: number;
  y: number;
  text: string | DiagramText;
  properties: Properties;
}

export interface DiagramEdge {
  id: string;
  type: "polyline";
  sourceNodeId: string;
  targetNodeId: string;
  text?: string | DiagramText;
}

interface DiagramData<Properties = WorkflowProperties> {
  nodes: DiagramNode<Properties>[];
  edges: DiagramEdge[];
}

export interface DiagramHistory {
  undoAble: boolean;
  redoAble: boolean;
}

export interface WorkflowDiagram<Properties = WorkflowProperties> {
  graph: {
    addNode(node: DiagramNode<Properties>): void;
    addEdge(edge: DiagramEdge): void;
    deleteNode(id: string): void;
    deleteEdge(id: string): void;
    updateText(id: string, title: string): void;
    setProperties(id: string, properties: Properties): void;
    updateEditConfig(options: { isSilentMode: boolean }): void;
    focusOn(options: { id: string }): void;
    fitView(horizontal: number, vertical: number): void;
    zoom(increase: boolean): void;
    undo(): void;
    redo(): void;
  };
  getValue(): DiagramData<Properties>;
  destroy(): void;
}

export interface PrototypeEditors {
  diagram<Properties = WorkflowProperties>(
    element: HTMLElement,
    data: DiagramData<Properties>,
    select: (node: DiagramNode<Properties>) => void,
    update: (history: DiagramHistory) => void,
  ): WorkflowDiagram<Properties>;
  code(
    element: HTMLElement,
    value: string,
    language: "javascript" | "markdown",
    update: (value: string) => void,
  ): { destroy(): void };
  parseYaml(value: string): unknown;
  stringifyYaml(value: unknown): string;
}

declare global {
  interface Window {
    SenlyEditors?: PrototypeEditors;
  }
}

let scriptLoad: Promise<PrototypeEditors> | undefined;

export function loadWorkflowEditor() {
  scriptLoad ??= new Promise<PrototypeEditors>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = editorScript;
    script.onload = () => {
      if (window.SenlyEditors) resolve(window.SenlyEditors);
      else reject(new Error("原型编辑器未完成初始化"));
    };
    script.onerror = () => reject(new Error("无法加载工作流编辑器"));
    document.head.append(script);
  });
  return scriptLoad;
}

export function diagramNode(node: WorkflowNode): DiagramNode {
  return {
    id: node.id,
    type: node.kind === "if-else" ? "diamond" : "rect",
    x: node.x,
    y: node.y,
    text: node.title,
    properties: { workflow: node },
  };
}

export function diagramData(source: WorkflowGraph): DiagramData {
  return {
    nodes: source.nodes.map(diagramNode),
    edges: source.edges.map((edge) => ({
      id: edge.id,
      type: "polyline",
      sourceNodeId: edge.source_id,
      targetNodeId: edge.target_id,
      text: edge.condition,
    })),
  };
}

function value(text: string | DiagramText | undefined) {
  return typeof text === "string" ? text : text?.value;
}

export function workflowGraph(diagram: DiagramData): WorkflowGraph {
  return {
    nodes: diagram.nodes.map((node) => ({
      ...node.properties.workflow,
      id: node.id,
      x: node.x,
      y: node.y,
      title: value(node.text) ?? node.properties.workflow.title,
    })),
    edges: diagram.edges.map((edge) => ({
      id: edge.id,
      source_id: edge.sourceNodeId,
      target_id: edge.targetNodeId,
      condition: value(edge.text) || "完成",
    })),
  };
}

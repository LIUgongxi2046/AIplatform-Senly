import { useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  ApplicationView,
  ApplicationWorkflowView,
  WorkflowNodeKind,
  WorkflowPackage,
  WorkflowPackagePreview,
} from "@senly/contracts/catalog";
import { useNavigate } from "react-router";
import { resourceKey } from "../../app/context";
import type { ScreenProps } from "../../app/SenlyApplication";
import { Dialog } from "../../components/Dialog";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { PageHead } from "../../shell/ShellChrome";
import {
  copyWorkflowPackage,
  exportWorkflowPackage,
  previewWorkflowPackage,
  replaceWorkflowPackage,
  scopeAllows,
} from "./api";
import { loadWorkflowEditor } from "./workflow-diagram";
import type { PrototypeEditors } from "./workflow-diagram";
import { workflowNodes } from "./workflow-nodes";

const templates = [
  [
    "门店经营日报",
    "Workflow",
    ["start", "tool", "knowledge-retrieval", "llm", "human-input", "end"],
  ],
  [
    "知识问答 Chatflow",
    "Chatflow",
    ["start", "knowledge-retrieval", "llm", "answer"],
  ],
  [
    "库存审批流程",
    "Workflow",
    ["start", "tool", "if-else", "human-input", "end"],
  ],
  [
    "文档处理流水线",
    "Workflow",
    ["datasource", "document-extractor", "knowledge-index"],
  ],
] as const satisfies readonly (readonly [
  string,
  WorkflowPackage["app"]["mode"],
  readonly WorkflowNodeKind[],
])[];

function templatePackage(
  template: (typeof templates)[number],
  dependencies: WorkflowPackage["workflow"]["dependencies"],
): WorkflowPackage {
  const [name, mode, types] = template;
  const nodes = types.map((kind, index) => {
    const entry = workflowNodes.find(([candidate]) => candidate === kind);
    if (!entry) throw new Error("模板节点尚未登记");
    return {
      id: `tpl-${index}`,
      kind,
      title: entry[1],
      x: 130 + (index % 3) * 230,
      y: 100 + Math.floor(index / 3) * 170,
    };
  });
  const edges = nodes.slice(0, -1).map((node, index) => ({
    id: `tpl-edge-${index}`,
    source_id: node.id,
    target_id: `tpl-${index + 1}`,
    condition: node.kind === "if-else" ? "IF" : "完成",
  }));
  if (nodes.some((node) => node.kind === "if-else"))
    edges.push({
      id: "tpl-else",
      source_id: "tpl-2",
      target_id: "tpl-4",
      condition: "ELSE",
    });
  return {
    kind: "senly-workflow",
    version: "2.0",
    app: { name, mode },
    workflow: { graph: { nodes, edges }, dependencies },
  };
}

function YamlEditor({
  editors,
  initial,
  onChange,
}: {
  editors: PrototypeEditors;
  initial: string;
  onChange: (value: string) => void;
}) {
  const element = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!element.current) throw new Error("缺少应用包编辑器容器");
    const editor = editors.code(element.current, initial, "markdown", onChange);
    element.current
      .querySelector(".cm-content")
      ?.setAttribute("aria-label", "应用包 YAML");
    return () => editor.destroy();
  }, [editors, initial, onChange]);
  return <div id="wf-dsl-editor" ref={element} />;
}

export function WorkflowPackageWorkbench({
  screen,
  application,
  current,
  projectId,
  editable,
  exportable,
  canCreate,
  route,
  navigationBar,
}: {
  screen: ScreenProps;
  application: ApplicationView;
  current: ApplicationWorkflowView;
  projectId: string;
  editable: boolean;
  exportable: boolean;
  canCreate: boolean;
  route: (screen: string, applicationId?: string) => string;
  navigationBar: ReactNode;
}) {
  const { api, context, navigation } = screen;
  const client = useQueryClient();
  const navigate = useNavigate();
  const [editorVersion, setEditorVersion] = useState(0);
  const [yaml, setYaml] = useState<string>();
  const [preview, setPreview] = useState<{
    result: WorkflowPackagePreview;
    revision: string;
    copyId: string;
  }>();
  const [mode, setMode] = useState<"copy" | "replace">("replace");
  const [copy, setCopy] = useState<ApplicationView>();
  const [status, setStatus] = useState("");
  const command = useRef<{ body: string; key: string }>(null);
  const downloadRequest = useRef<AbortController>(null);
  const { application_id: app, application_revision: revision } = current;
  useEffect(() => () => downloadRequest.current?.abort(), [app, revision]);
  const editors = useQuery({
    queryKey: ["workflow-editors"],
    queryFn: loadWorkflowEditor,
  });
  const source = useQuery({
    queryKey: resourceKey(context, "workflow-package", [app, revision]),
    enabled: exportable && current.workflow !== null,
    retry: false,
    queryFn: ({ signal }) => exportWorkflowPackage(api, app, revision, signal),
  });
  const editorValue =
    (source.data && editors.data?.stringifyYaml(source.data)) ?? "";
  const legacy = preview && "format" in preview.result ? preview.result : null;
  const currentPackage =
    preview && "kind" in preview.result ? preview.result : legacy?.package;
  const inspect = useMutation({
    mutationFn: async (candidate?: WorkflowPackage) => {
      if (!editors.data) throw new Error("应用包编辑器尚未加载");
      let value: unknown = candidate;
      if (candidate === undefined) {
        const text = yaml ?? editorValue;
        if (new TextEncoder().encode(text).length > 2_000_000)
          throw new Error("应用包超过 2 MB");
        try {
          value = editors.data.parseYaml(text);
        } catch {
          throw new Error("YAML 读取失败，请检查格式");
        }
      }
      const checkedPackage = await previewWorkflowPackage(
        api,
        app,
        value,
        new AbortController().signal,
      );
      return { result: checkedPackage, revision, copyId: crypto.randomUUID() };
    },
    onSuccess: (result, template) => {
      setMode(canCreate && (!template || !editable) ? "copy" : "replace");
      setPreview(result);
    },
  });
  const save = useMutation({
    mutationFn: async (fields: FormData) => {
      if (!preview || !currentPackage || fields.get("reviewed") !== "on")
        throw new Error("请确认当前应用包的变量、依赖和凭证映射");
      const secrets = (
        currentPackage.workflow.environment_variables ?? []
      ).filter((item) => item.type === "secret");
      const body = {
        package: currentPackage,
        reviewed: true as const,
        credential_bindings: Object.fromEntries(
          secrets.map((item) => [
            item.name,
            String(fields.get(`credential-${item.name}`)).trim(),
          ]),
        ),
      };
      const copyBody = {
        ...body,
        application_id: preview.copyId,
        name: String(fields.get("name") ?? "").trim(),
      };
      const payload = JSON.stringify([
        mode,
        preview.revision,
        mode === "copy" ? copyBody : body,
      ]);
      if (command.current?.body !== payload)
        command.current = { body: payload, key: crypto.randomUUID() };
      const signal = new AbortController().signal;
      if (mode === "copy") {
        const copied = await copyWorkflowPackage(
          api,
          app,
          copyBody,
          command.current.key,
          preview.revision,
          signal,
        );
        return { copy: copied };
      }
      const saved = await replaceWorkflowPackage(
        api,
        app,
        body,
        command.current.key,
        preview.revision,
        signal,
      );
      return { saved };
    },
    onSuccess: async (result) => {
      if (result.copy) {
        setPreview(undefined);
        setCopy(result.copy);
      } else {
        client.setQueryData(
          resourceKey(context, "application-workflow", app),
          result.saved,
        );
      }
      await client.invalidateQueries({
        queryKey: resourceKey(context, "project-configuration", projectId),
      });
      if (result.saved) await navigate(route("F02"));
    },
  });
  const openCopy = useMutation({
    mutationFn: async (applicationId: string) => {
      const session = await api.session(new AbortController().signal);
      if (!scopeAllows(session, context, applicationId, "application.read"))
        throw new Error("打开副本需要该应用的读取权限");
      return applicationId;
    },
    onSuccess: async (applicationId) => {
      await client.invalidateQueries({
        queryKey: resourceKey(context, "project-configuration", projectId),
      });
      await navigate(route("F02", applicationId));
    },
  });
  const content = currentPackage?.workflow;

  const download = useMutation({
    mutationFn: async () => {
      if (!editors.data) throw new Error("应用包编辑器尚未加载");
      setStatus("");
      const request = new AbortController();
      downloadRequest.current = request;
      const selected = await exportWorkflowPackage(
        api,
        app,
        revision,
        request.signal,
      );
      return { value: editors.data.stringifyYaml(selected), request };
    },
    onSuccess: ({ value, request }) => {
      if (request.signal.aborted) return;
      setEditorVersion((version) => version + 1);
      setYaml(undefined);
      const url = URL.createObjectURL(
        new Blob([value], { type: "application/yaml" }),
      );
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `Senly-${app}-v${revision}.yaml`;
      anchor.click();
      URL.revokeObjectURL(url);
      setStatus("当前草稿已导出");
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate(new FormData(event.currentTarget));
  }

  return (
    <>
      <PageHead
        title="流程模板与 DSL"
        breadcrumb={navigation?.breadcrumb ?? []}
        actions={
          <>
            <button
              type="button"
              className="button"
              disabled={
                !exportable ||
                !source.data ||
                !editors.data ||
                inspect.isPending ||
                download.isPending
              }
              title={exportable ? undefined : "需要应用导出权限"}
              onClick={() => download.mutate()}
            >
              导出 DSL
            </button>
            <button
              type="button"
              className="button primary"
              disabled={
                (!editable && !canCreate) ||
                !editors.data ||
                source.isLoading ||
                inspect.isPending ||
                save.isPending ||
                download.isPending
              }
              onClick={() => inspect.mutate(undefined)}
            >
              导入 DSL
            </button>
          </>
        }
      />
      {navigationBar}
      <div className="grid-two">
        <section className="panel panel-pad">
          <h2>应用包 YAML</h2>
          {editors.data && !source.isLoading && (
            <YamlEditor
              key={editorVersion}
              editors={editors.data}
              initial={editorValue}
              onChange={setYaml}
            />
          )}
          {(editors.isPending || source.isLoading) && (
            <StatusPanel state="loading" />
          )}
          {editors.isError && <ErrorPanel error={editors.error} />}
          {source.isError && <ErrorPanel error={source.error} />}
          {download.isError && <ErrorPanel error={download.error} />}
          {inspect.isError && <ErrorPanel error={inspect.error} />}
          <div id="wf-dsl-status" role="status">
            {status}
          </div>
        </section>
        <section className="panel panel-pad">
          <h2>流程模板</h2>
          <div className="template-list">
            {templates.map((template) => (
              <button
                key={template[0]}
                type="button"
                className="template-card"
                disabled={
                  (!editable && !canCreate) ||
                  !editors.data ||
                  inspect.isPending ||
                  save.isPending ||
                  download.isPending
                }
                onClick={() =>
                  inspect.mutate(
                    templatePackage(
                      template,
                      application.definition.dependency_versions,
                    ),
                  )
                }
              >
                <strong>{template[0]}</strong>
                <span>{template[2].length} 个节点 · 使用模板</span>
              </button>
            ))}
          </div>
        </section>
      </div>
      {preview && (
        <Dialog
          title="检查流程应用包"
          closeDisabled={currentPackage != null && save.isPending}
          close={() => {
            save.reset();
            setPreview(undefined);
          }}
        >
          {legacy && legacy.dependency_review.length > 0 && (
            <section aria-label="旧版依赖绑定">
              <h3>旧版依赖绑定</h3>
              <ul>
                {legacy.dependency_review.map((item) => (
                  <li key={`${item.kind}:${item.name}`}>
                    {item.name} · {item.source_version} ·{" "}
                    {item.binding
                      ? `${item.binding.resource_id}@${item.binding.version}`
                      : "待绑定"}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {legacy && legacy.issues.length > 0 && (
            <ul role="status">
              {legacy.issues.map((issue, index) => (
                <li key={`${index}:${issue}`}>{issue}</li>
              ))}
            </ul>
          )}
          {content && currentPackage && (
            <>
              <p>
                {currentPackage.app.name} · {content.graph.nodes.length} 个节点
                ·{" "}
                {[
                  content.input_variables,
                  content.environment_variables,
                  content.conversation_variables,
                  content.system_variables,
                ].reduce(
                  (count, group) => count + (group?.length ?? 0),
                  0,
                )}{" "}
                个变量 · {content.dependencies.length} 项依赖
              </p>
              {content.features && "opening_message" in content.features && (
                <p>包含 {currentPackage.app.mode} 的应用功能配置</p>
              )}
              {content.triggers && content.triggers.length > 0 && (
                <p>包含 {content.triggers.length} 项触发器草稿配置</p>
              )}
              <form id="wf-import-confirm-form" onSubmit={submit}>
                <label className="field">
                  导入方式
                  <select
                    name="mode"
                    value={mode}
                    disabled={save.isPending}
                    onChange={(event) =>
                      setMode(
                        event.target.value === "copy" ? "copy" : "replace",
                      )
                    }
                  >
                    {canCreate && <option value="copy">创建独立副本</option>}
                    {editable && <option value="replace">替换当前草稿</option>}
                  </select>
                </label>
                {mode === "copy" && (
                  <>
                    <label className="field">
                      副本名称
                      <input
                        name="name"
                        defaultValue={`${currentPackage.app.name.slice(0, 190)} · 导入副本`}
                        maxLength={200}
                        required
                      />
                    </label>
                    {content.environment_variables?.some(
                      (item) => item.type === "secret",
                    ) && (
                      <p>
                        凭证须授权给副本应用编号 <code>{preview.copyId}</code>。
                      </p>
                    )}
                  </>
                )}
                {(content.environment_variables ?? [])
                  .filter((item) => item.type === "secret")
                  .map((item) => (
                    <label className="field" key={item.name}>
                      凭证映射 · {item.name}
                      <input
                        name={`credential-${item.name}`}
                        required
                        placeholder="企业凭证引用编号"
                      />
                    </label>
                  ))}
                <label className="review-checks">
                  <input name="reviewed" type="checkbox" required />
                  已检查输入变量、依赖版本和凭证引用
                  {mode === "replace" && "，替换操作只修改草稿"}
                </label>
                {save.isError && <ErrorPanel error={save.error} />}
                <button
                  type="submit"
                  className="button primary"
                  disabled={
                    save.isPending || (mode === "copy" ? !canCreate : !editable)
                  }
                >
                  确认导入
                </button>
              </form>
            </>
          )}
        </Dialog>
      )}
      {copy && (
        <Dialog
          title="独立副本已创建"
          closeDisabled={openCopy.isPending}
          close={() => {
            openCopy.reset();
            setCopy(undefined);
          }}
        >
          <p>
            {copy.name} · <code>{copy.application_id}</code>
          </p>
          {openCopy.isError && <ErrorPanel error={openCopy.error} />}
          <button
            type="button"
            className="button primary"
            disabled={openCopy.isPending}
            onClick={() => openCopy.mutate(copy.application_id)}
          >
            打开副本编排
          </button>
        </Dialog>
      )}
    </>
  );
}

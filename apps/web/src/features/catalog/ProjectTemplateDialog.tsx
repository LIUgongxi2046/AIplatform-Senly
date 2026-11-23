import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import type {
  ApplicationView,
  ProjectCreateInput,
  ProjectView,
} from "@senly/contracts/catalog";
import type { ViewContext } from "../../app/context";
import { Dialog } from "../../components/Dialog";
import { ErrorPanel } from "../../components/States";
import type { ApiClient } from "../../lib/api";
import { createProject } from "./api";
import { domainLabel, projectTypes, templateKinds } from "./project-directory";

type Template = { project: ProjectView; application: ApplicationView };

export function ProjectTemplateDialog({
  api,
  context,
  templates,
  owners,
  domains,
  close,
  created,
}: {
  api: ApiClient;
  context: ViewContext;
  templates: Template[];
  owners: Map<string, string>;
  domains: Map<string, string | null>;
  close: () => void;
  created: (project: ProjectView) => void;
}) {
  const [templateId, setTemplateId] = useState(
    templates[0]?.application.application_id ?? "",
  );
  const selected = templates.find(
    (item) => item.application.application_id === templateId,
  );
  const request = useRef<{ digest: string; key: string }>(null);
  const mutation = useMutation({
    mutationFn: (body: ProjectCreateInput) => {
      const digest = JSON.stringify(body);
      if (request.current?.digest !== digest)
        request.current = { digest, key: crypto.randomUUID() };
      return createProject(
        api,
        body,
        request.current.key,
        new AbortController().signal,
      );
    },
    onSuccess: created,
  });

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selected || !context.scope_id || mutation.isPending) return;
    const form = new FormData(event.currentTarget);
    const project = selected.project;
    const domain = String(form.get("domain")).trim();
    mutation.mutate({
      name: String(form.get("name")).trim(),
      owner_id: String(form.get("owner")),
      definition: {
        ...project.definition,
        scope_ref: context.scope_id,
        business_domain_ref: domains.get(domain) ?? null,
        business_domain_label: domain,
        development_team: String(form.get("team")).trim(),
        description: String(form.get("description")).trim(),
      },
      template: {
        project_id: project.project_id,
        project_revision: project.revision,
        application_id: selected.application.application_id,
        application_revision: selected.application.revision,
      },
    });
  };

  return (
    <Dialog
      title="创建开发项目"
      close={close}
      closeLabel="取消"
      closeDisabled={mutation.isPending}
    >
      <form onSubmit={submit}>
        <div className="dev8-create-summary">
          <strong>选择起始模板，建立独立项目。</strong>
          <br />
          保留模板的固定配置和依赖版本。运行、评估和发布记录从新项目开始。
        </div>
        <div className="form-grid">
          <label className="field">
            <span>项目名称</span>
            <input
              name="name"
              required
              maxLength={60}
              placeholder="例如：门店接口核查"
            />
          </label>
          <label className="field">
            <span>起始模板</span>
            <select
              name="template"
              required
              value={templateId}
              onChange={(event) => setTemplateId(event.target.value)}
              disabled={templates.length === 0}
            >
              {templates.length === 0 && <option value="">暂无可读模板</option>}
              {templates.map(({ project, application }) => (
                <option
                  key={application.application_id}
                  value={application.application_id}
                >
                  {project.name} · {application.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>项目类型</span>
            <select
              name="type"
              value={selected?.application.definition.kind ?? ""}
              disabled={!selected}
              onChange={(event) => {
                const application = templates.find(
                  (item) =>
                    item.project.project_id === selected?.project.project_id &&
                    item.application.definition.kind === event.target.value,
                )?.application;
                if (application) setTemplateId(application.application_id);
              }}
            >
              {!selected && <option value="">请选择起始模板</option>}
              {templateKinds.map((kind) => (
                <option
                  key={kind}
                  value={kind}
                  disabled={
                    !templates.some(
                      (item) =>
                        item.project.project_id ===
                          selected?.project.project_id &&
                        item.application.definition.kind === kind,
                    )
                  }
                >
                  {projectTypes[kind]}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>业务分类</span>
            <select
              name="domain"
              required
              key={templateId}
              defaultValue={selected ? domainLabel(selected.project) : ""}
            >
              <option value="">选择业务分类</option>
              {[...domains.keys()].map((label) => (
                <option key={label}>{label}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>研发团队</span>
            <input
              name="team"
              required
              maxLength={128}
              key={templateId}
              defaultValue={selected?.project.definition.development_team ?? ""}
            />
          </label>
          <label className="field">
            <span>业务负责人</span>
            <select
              name="owner"
              required
              key={templateId}
              defaultValue={selected?.project.owner_id ?? context.principal_id}
            >
              {[...owners].map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="field">
          <span>项目目标</span>
          <textarea
            name="description"
            rows={3}
            required
            maxLength={2000}
            key={templateId}
            defaultValue={selected?.project.definition.description ?? ""}
          />
        </label>
        {mutation.isError && <ErrorPanel error={mutation.error} />}
        {!selected && (
          <p className="caption">当前范围没有可选择的项目和应用修订。</p>
        )}
        <div className="form-actions">
          <button
            type="submit"
            className="button primary"
            disabled={!selected || !context.scope_id || mutation.isPending}
          >
            {mutation.isPending ? "正在创建" : "创建项目"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

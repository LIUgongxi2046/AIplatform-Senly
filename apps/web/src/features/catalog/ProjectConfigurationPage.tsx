import { useState } from "react";
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ModelView } from "@senly/contracts/capabilities";
import type { ApplicationView, ProjectView } from "@senly/contracts/catalog";
import { Link, useNavigate } from "react-router";
import { useStore } from "zustand";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { unsavedStore } from "../../app/unsaved";
import { Dialog } from "../../components/Dialog";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { PageHead, icon } from "../../shell/ShellChrome";
import { ApplicationSchemaFields } from "./ApplicationSchemaFields";
import { DependencyBindingDialog } from "./DependencyBindingDialog";
import { InferencePolicyForm } from "./InferencePolicyForm";
import { projectConfigurationQuery, readAll } from "./api";
import { projectTabs } from "../../app/routes";
import {ProjectTabs} from "../../shell/ProjectTabs";
import { modelPageValidator } from "../model_gateway/api";
import { loadDependencyOptions } from "./dependency-options";
import type { ReadToolChoice } from "./dependency-options";
import {
  developerLabel,
  isBlocked,
  projectRoute,
  projectStage,
  projectTypes,
} from "./project-directory";

function Panel({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="panel panel-pad" aria-label={title}>
      <div className="panel-head">
        <h2>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function FixedDependencies({
  api,
  context,
  application,
  models,
  source,
  editable,
  saved,
}: Pick<ScreenProps, "api" | "context"> & {
  application: ApplicationView;
  models: ModelView[];
  source: string;
  editable: boolean;
  saved: (result: ApplicationView) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [toolDetail, setToolDetail] = useState<ReadToolChoice | null>(null);
  const dirty = useStore(unsavedStore, (state) =>
    state.forms.has("D02:" + application.application_id),
  );
  const bindings = application.definition.dependency_bindings;
  const options = useQuery({
    queryKey: resourceKey(context, "project-dependency-options"),
    enabled: editing || Boolean(bindings),
    queryFn: ({ signal }) => loadDependencyOptions(api, context, signal),
  });
  const modelLookup = new Map(models.map((model) => [model.model_id, model]));
  const categories = new Map(
    bindings
      ? [
          [bindings.skill.resource_id, "Skill"],
          [bindings.knowledge.resource_id, "知识"],
          [bindings.read_tool.resource_id, "工具"],
        ]
      : [],
  );
  return (
    <Panel
      title="固定依赖清单"
      action={
        <button
          type="button"
          className="button"
          disabled={!editable || dirty}
          onClick={() => setEditing(true)}
        >
          绑定依赖
        </button>
      }
    >
      <div className="table-wrap dev4-table">
        <table aria-label="固定依赖清单">
          <thead>
            <tr>
              <th>类别</th>
              <th>资产 / 版本</th>
              <th>权限与使用范围</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {application.definition.dependency_versions.map((dependency) => {
              const id = dependency.resource_id;
              const model = modelLookup.get(id);
              const versionMatches = (item: { binding: typeof dependency }) =>
                item.binding.resource_id === id &&
                item.binding.version === dependency.version;
              const skill = options.data?.skills.find(versionMatches);
              const doc = options.data?.knowledge.find(versionMatches);
              const tool = options.data?.tools.find(versionMatches);
              const category =
                categories.get(id) ?? (model ? "模型" : "固定资源");
              const canReadSkill = options.data?.skills.some(
                (item) => item.binding.resource_id === id,
              );
              const canReadDoc = options.data?.knowledge.some(
                (item) => item.binding.resource_id === id,
              );
              const params = new URLSearchParams({
                model: id,
                revision: dependency.version,
                return: source,
              });
              const skillQuery = new URLSearchParams({
                skill: id,
                revision: dependency.version,
                return: source,
              });
              const knowledgeQuery = new URLSearchParams({
                document: id,
                version: dependency.version,
                return: source,
              });
              return (
                <tr key={id}>
                  <td>{category}</td>
                  <td>
                    {skill?.name ??
                      doc?.name ??
                      tool?.name ??
                      model?.name ??
                      id}
                    <small>r{dependency.version}</small>
                  </td>
                  <td>
                    {skill?.scope ??
                      doc?.scope ??
                      tool?.scope ??
                      (model ? "当前可读取" : "使用范围未登记")}
                    {tool && <small>{tool.credential}</small>}
                    {model?.revision === dependency.version && (
                      <small>{model.definition.region}</small>
                    )}
                  </td>
                  <td>
                    {canReadSkill ? (
                      <Link className="text-button" to={"/S02?" + skillQuery}>
                        查看技能
                      </Link>
                    ) : canReadDoc ? (
                      <>
                        <Link
                          className="text-button"
                          to={"/K19?" + knowledgeQuery}
                        >
                          查看企业正文
                        </Link>
                        {doc?.published && (
                          <Link
                            className="text-button"
                            to={"/K10?" + knowledgeQuery}
                          >
                            检索验证
                          </Link>
                        )}
                      </>
                    ) : tool ? (
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => setToolDetail(tool)}
                      >
                        查看工具
                      </button>
                    ) : model ? (
                      <Link className="text-button" to={`/M04?${params}`}>
                        查看模型
                      </Link>
                    ) : (
                      "暂无详情入口"
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {editing && options.data && (
        <DependencyBindingDialog
          api={api}
          application={application}
          choices={options.data}
          close={() => setEditing(false)}
          saved={saved}
        />
      )}
      {editing && !options.data && (
        <Dialog title="绑定项目依赖" close={() => setEditing(false)}>
          {options.isError ? (
            <ErrorPanel error={options.error} />
          ) : (
            <StatusPanel state="loading" />
          )}
        </Dialog>
      )}
      {toolDetail && (
        <Dialog title={toolDetail.name} close={() => setToolDetail(null)}>
          <dl className="dev4-facts">
            <div>
              <dt>工具编号</dt>
              <dd>{toolDetail.toolId}</dd>
            </div>
            <div>
              <dt>固定修订</dt>
              <dd>r{toolDetail.binding.version}</dd>
            </div>
            <div>
              <dt>只读范围</dt>
              <dd>{toolDetail.scope}</dd>
            </div>
            <div>
              <dt>凭证引用</dt>
              <dd>{toolDetail.credential}</dd>
            </div>
          </dl>
        </Dialog>
      )}
    </Panel>
  );
}

function ConfigurationFacts({
  api,
  context,
  project,
  application,
  readableSchemaRefs,
  debug,
  evaluate,
}: Pick<ScreenProps, "api" | "context"> & {
  project: ProjectView;
  application: ApplicationView;
  readableSchemaRefs: ReadonlySet<string>;
  debug: string;
  evaluate: string;
}) {
  const facts = [
    ["业务负责人", project.owner_display_name ?? project.owner_id],
    ["研发负责人", developerLabel(project)],
    ["应用形态", projectTypes[application.definition.kind]],
    ["源业务系统", "未记录"],
    [
      "入口",
      application.definition.channel_config_refs.join(" / ") || "未登记",
    ],
  ];
  return (
    <aside>
      <Panel title="项目规范">
        <dl className="dev4-facts">
          {facts.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
          <div>
            <dt>配置指纹</dt>
            <dd>
              <code>{application.configuration_checksum ?? "未记录"}</code>
            </dd>
          </div>
        </dl>
      </Panel>
      <Panel title="输入 / 输出">
        <ApplicationSchemaFields
          api={api}
          context={context}
          reference={application.definition.input_schema_ref}
          readable={readableSchemaRefs.has(
            application.definition.input_schema_ref,
          )}
          label="输入 Schema"
        />
        <ApplicationSchemaFields
          api={api}
          context={context}
          reference={application.definition.output_schema_ref}
          readable={readableSchemaRefs.has(
            application.definition.output_schema_ref,
          )}
          label="输出 Schema"
        />
        <Link className="button primary" to={debug}>
          带入调试
        </Link>
      </Panel>
      <Panel title="研发下一步">
        <ol className="dev4-next">
          <li>固定知识、Skill 和工具版本</li>
          <li>用边界输入运行节点与规范检查</li>
          <li>进入固定样本评估，形成发布依据</li>
          <li>完成独立签核后提交环境发布</li>
        </ol>
        <Link className="button" to={evaluate}>
          进入评估
        </Link>
      </Panel>
    </aside>
  );
}

export default function ProjectConfigurationPage({
  api,
  context,
  params,
  navigation,
}: ScreenProps) {
  const navigate = useNavigate();
  const projectId = params.get("project");
  const selectedApplication = params.get("application");
  const source = `#D02?${params}`;
  const returnTo = params.get("return") ?? "";
  const back = /^#\/?D01(?:\?|$)/.test(returnTo)
    ? `/${returnTo.replace(/^#\/?/, "")}`
    : "/D01";
  const [receipt, setReceipt] = useState<ApplicationView | null>(null);
  const query = useQuery(projectConfigurationQuery(api, context, projectId ?? ""));
  const modelQuery = useQuery({
    queryKey: resourceKey(context, "configuration-models"),
    staleTime: 15_000,
    enabled: Boolean(projectId),
    queryFn: ({signal}) => readAll(q => api.read(`/api/v1/models?${q}`, modelPageValidator, signal)),
  });

  const title = (
    <PageHead
      title="配置与依赖"
      breadcrumb={navigation?.breadcrumb ?? []}
      actions={
        <Link className="button" to={back}>
          返回
        </Link>
      }
    />
  );
  if (!projectId)
    return (
      <div className="dev4">
        {title}
        <StatusPanel state="empty">请从开发项目目录选择一个项目。</StatusPanel>
      </div>
    );
  if (query.isLoading)
    return (
      <div className="dev4">
        {title}
        <ProjectTabs id="D02" params={params} />
        <StatusPanel state="loading" />
      </div>
    );
  if (query.isError || !query.data)
    return (
      <div className="dev4">
        {title}
        <ProjectTabs id="D02" params={params} />
        <ErrorPanel error={query.error} onRead={query.refetch} />
      </div>
    );

  const {
    project,
    projects,
    applications,
    editable,
    readableSchemaRefs,
  } = query.data;
  const models = modelQuery.data;
  const application = selectedApplication
    ? applications.find((item) => item.application_id === selectedApplication)
    : applications[0];
  const to = (target: string) =>
    projectRoute(
      project,
      target,
      source,
      application?.application_id,
    );
  const changeProject = (id: string) => {
    const query = new URLSearchParams({ project: id });
    if (returnTo) query.set("return", returnTo);
    void navigate(`/D02?${query}`);
  };
  async function saved(result: ApplicationView) {
    const current = await query.refetch({ throwOnError: true });
    if (
      !current.data?.applications.some(
        (item) =>
          item.application_id === result.application_id &&
          item.version === result.version,
      )
    ) {
      throw new Error("当前应用草稿已有更新，请核对最新修订");
    }
    setReceipt(result);
  }

  return (
    <div className="dev4">
      {title}
      <div className="dev4-context">
        <div className="dev4-context-title">
          <span className="icon-tile">{icon("workflow")}</span>
          <div>
            <strong>{project.name}</strong>
            <small>
              {[
                application && projectTypes[application.definition.kind],
                project.definition.development_team,
                `草稿 r${application?.revision ?? project.revision}`,
              ]
                .filter(Boolean)
                .join(" · ")}
            </small>
          </div>
        </div>
        <div className="dev4-context-actions">
          <label>
            <span className="sr-only">当前开发项目</span>
            <select
              aria-label="当前开发项目"
              value={projectId}
              onChange={(event) => changeProject(event.target.value)}
            >
              {projects.map((item) => (
                <option key={item.project_id} value={item.project_id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          {applications.length > 1 && (
            <label>
              <span className="sr-only">当前应用</span>
              <select
                aria-label="当前应用"
                value={application?.application_id ?? ""}
                onChange={(event) => {
                  const query = new URLSearchParams(params);
                  query.set("application", event.target.value);
                  void navigate(`/D02?${query}`);
                }}
              >
                {applications.map((item) => (
                  <option key={item.application_id} value={item.application_id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <span
            className={`dev4-badge ${isBlocked(project) ? "warn" : "good"}`}
          >
            {projectStage(project)}
          </span>
          <Link className="button" to={to("F02")}>
            打开编排
          </Link>
          <Link className="button primary" to={to("D04")}>
            发布核查
          </Link>
        </div>
      </div>
      <nav
        className="section-nav persistent-secondary nav7-secondary"
        aria-label="当前项目功能"
      >
        {projectTabs.map(([target, label]) => (
          <Link
            key={target}
            className={
              target === "D02" ? "section-link selected" : "section-link"
            }
            aria-current={target === "D02" ? "page" : undefined}
            to={target === "D02" ? `/D02?${params}` : to(target)}
          >
            {label}
          </Link>
        ))}
      </nav>
      {application ? (
        <div className="dev4-two">
          <section>
            <Panel title="推理与运行策略">
              {receipt?.application_id === application.application_id &&
                receipt.revision === application.revision && (
                  <p role="status">已保存应用草稿 r{receipt.revision}</p>
                )}
              {modelQuery.isError ? <ErrorPanel error={modelQuery.error} onRead={modelQuery.refetch} />
                : !models ? <StatusPanel state="loading" /> : <InferencePolicyForm
                key={`${application.application_id}/${application.version}`}
                api={api}
                application={application}
                models={models}
                editable={editable.includes(application.application_id)}
                saved={saved}
                reload={async () => {
                  await query.refetch({ throwOnError: true });
                }}
              />}
            </Panel>
            {models && <FixedDependencies
              key={application.application_id}
              api={api}
              context={context}
              application={application}
              models={models}
              source={source}
              editable={editable.includes(application.application_id)}
              saved={saved}
            />}
          </section>
          <ConfigurationFacts
            api={api}
            context={context}
            project={project}
            application={application}
            readableSchemaRefs={readableSchemaRefs}
            debug={
              to("D03") +
              "&" +
              new URLSearchParams({
                revision: application.revision,
              })
            }
            evaluate={to("J01")}
          />
        </div>
      ) : (
        <StatusPanel state="empty">当前项目没有可读取的应用草稿。</StatusPanel>
      )}
    </div>
  );
}

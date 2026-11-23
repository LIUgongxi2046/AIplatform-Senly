import { useRef, useState } from "react";
import type { ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  ApplicationView,
  ApplicationWorkflowView,
  PluginTriggerDraft,
  WorkflowTriggerDraft,
} from "@senly/contracts/catalog";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import { PageHead } from "../../shell/ShellChrome";
import { PublishedTriggers } from "../runtime/TriggersPage";
import { WorkflowConfigurationBoundary } from "./WorkflowConfigurationBoundary";
import {
  readApplication,
  readPublishedApplication,
  updateApplication,
} from "./api";

const kinds = {
  SCHEDULE: "定时触发",
  WEBHOOK: "Webhook 触发",
  PLUGIN: "插件事件",
} as const;
const plugins = ["企业微信", "飞书", "GitHub"] as const;

function TriggerForm({
  draft,
  credentials,
  disabled,
  status,
  save,
}: {
  draft: WorkflowTriggerDraft | null;
  credentials: string[];
  disabled: boolean;
  status: string;
  save: (value: WorkflowTriggerDraft) => void;
}) {
  const [kind, setKind] = useState<WorkflowTriggerDraft["kind"]>(
    draft?.kind ?? "SCHEDULE",
  );
  return (
    <form
      id="platform-workflow-settings"
      onSubmit={(event) => {
        event.preventDefault();
        if (disabled) return;
        const fields = new FormData(event.currentTarget);
        const value = (key: string) => String(fields.get(key) ?? "").trim();
        const name = value("name");
        const enabled = value("enabled") === "true";
        if (kind === "SCHEDULE") {
          save({
            kind,
            name,
            enabled,
            cron: value("cron"),
            timezone: value("timezone"),
          });
        } else if (kind === "WEBHOOK") {
          save({
            kind,
            name,
            enabled,
            path: value("path"),
            credential_variable: value("credential"),
          });
        } else {
          save({
            kind,
            name,
            enabled,
            plugin: value("plugin") as PluginTriggerDraft["plugin"],
            event: value("event"),
            credential_variable: value("credential"),
          });
        }
      }}
    >
      <div className="form-grid">
        <label className="field">
          触发器名称
          <input
            name="name"
            aria-label="触发器名称"
            required
            maxLength={200}
            defaultValue={draft?.name}
            placeholder="每日经营日报"
            disabled={disabled}
          />
        </label>
        <label className="field">
          触发类型
          <select
            name="kind"
            aria-label="触发类型"
            value={kind}
            disabled={disabled}
            onChange={(event) =>
              setKind(event.target.value as WorkflowTriggerDraft["kind"])
            }
          >
            {Object.entries(kinds).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Cron
          <input
            name="cron"
            aria-label="Cron"
            required
            maxLength={128}
            defaultValue={
              draft?.kind === "SCHEDULE" ? draft.cron : "0 9 * * 1-5"
            }
            disabled={disabled || kind !== "SCHEDULE"}
          />
        </label>
        <label className="field">
          时区
          <input
            name="timezone"
            aria-label="时区"
            required
            maxLength={64}
            defaultValue={
              draft?.kind === "SCHEDULE" ? draft.timezone : "Asia/Shanghai"
            }
            disabled={disabled || kind !== "SCHEDULE"}
          />
        </label>
        <label className="field">
          Webhook路径
          <input
            name="path"
            aria-label="Webhook路径"
            required
            maxLength={256}
            defaultValue={draft?.kind === "WEBHOOK" ? draft.path : undefined}
            placeholder="/hooks/daily-report"
            disabled={disabled || kind !== "WEBHOOK"}
          />
        </label>
        <label className="field">
          插件
          <select
            name="plugin"
            aria-label="插件"
            defaultValue={draft?.kind === "PLUGIN" ? draft.plugin : plugins[0]}
            disabled={disabled || kind !== "PLUGIN"}
          >
            {plugins.map((plugin) => (
              <option key={plugin}>{plugin}</option>
            ))}
          </select>
        </label>
        <label className="field">
          事件
          <input
            name="event"
            aria-label="事件"
            required
            maxLength={200}
            defaultValue={draft?.kind === "PLUGIN" ? draft.event : undefined}
            placeholder="审批完成"
            disabled={disabled || kind !== "PLUGIN"}
          />
        </label>
        <label className="field">
          认证
          <select
            name="credential"
            aria-label="认证"
            required
            disabled={disabled || kind === "SCHEDULE"}
            defaultValue={
              draft && draft.kind !== "SCHEDULE"
                ? draft.credential_variable
                : ""
            }
          >
            <option value="">
              {credentials.length
                ? "选择环境凭证变量"
                : "请在变量页登记环境凭证变量"}
            </option>
            {credentials.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label className="field">
          状态
          <select
            name="enabled"
            aria-label="状态"
            defaultValue={String(draft?.enabled ?? true)}
            disabled={disabled}
          >
            <option value="true">启用</option>
            <option value="false">停用</option>
          </select>
        </label>
      </div>
      <div className="form-actions">
        <button className="button primary" type="submit" disabled={disabled}>
          保存触发器
        </button>
        <span role="status">{status}</span>
      </div>
    </form>
  );
}

export default function WorkflowTriggerWorkbench({
  screen,
  application,
  current,
  projectId,
  editable,
  route,
  navigationBar,
}: {
  screen: ScreenProps;
  application: ApplicationView;
  current: ApplicationWorkflowView;
  projectId: string;
  editable: boolean;
  route: (id: string) => string;
  navigationBar: ReactNode;
}) {
  const { api, context, navigation } = screen;
  const client = useQueryClient();
  const [editing, setEditing] = useState<string | null>(null);
  const [selectedRelease, setSelectedRelease] = useState<string | null>(null);
  const command = useRef<{ signature: string; key: string } | null>(null);
  const app = application.application_id;
  const drafts = application.definition.workflow_triggers ?? [];
  const pointer = application.release_pointer;
  const hasRelease = pointer?.status === "ACTIVE";
  const published = useQuery({
    queryKey: resourceKey(context, "published-trigger-configuration", {
      applicationId: app,
      manifestId: pointer?.manifest_id,
    }),
    queryFn: ({ signal }) => readPublishedApplication(api, app, signal),
    enabled: hasRelease,
  });
  const release = hasRelease && published.isSuccess ? published.data : null;
  const fixed = release?.definition.workflow_triggers ?? [];
  const pending = application.status === "Published" ? [] : drafts;
  const selected = fixed.find((item) => item.name === selectedRelease) ?? null;
  const credentials = (current.workflow?.variables ?? [])
    .filter((item) => item.scope === "ENVIRONMENT" && item.type === "secret")
    .map((item) => item.name);
  const save = useMutation({
    mutationFn: async (trigger: WorkflowTriggerDraft) => {
      const name = editing ?? trigger.name;
      const index = drafts.findIndex((item) => item.name === name);
      const next = [...drafts];
      if (index < 0) next.push(trigger);
      else next[index] = trigger;
      const definition = { ...application.definition, workflow_triggers: next };
      const signature = JSON.stringify([application.version, definition]);
      if (command.current?.signature !== signature) {
        command.current = { signature, key: crypto.randomUUID() };
      }
      const signal = new AbortController().signal;
      await updateApplication(
        api,
        application,
        { definition },
        command.current.key,
        signal,
      );
      return readApplication(api, app, signal);
    },
    onSuccess: async () => {
      command.current = null;
      setEditing(null);
      await Promise.all([
        client.invalidateQueries({
          queryKey: resourceKey(context, "project-configuration", projectId),
        }),
        client.invalidateQueries({
          queryKey: resourceKey(context, "application-workflow", app),
        }),
      ]);
    },
  });
  const draft =
    selected ?? drafts.find((item) => item.name === editing) ?? null;
  const formCredentials =
    selected && selected.kind !== "SCHEDULE"
      ? [...new Set([...credentials, selected.credential_variable])]
      : credentials;
  return (
    <>
      <PageHead title="流程触发器" breadcrumb={navigation?.breadcrumb ?? []} />
      {navigationBar}
      <div className="state-strip">
        <strong>{application.name}</strong>
        <span>{app}</span>
        <span className="pill">
          {application.status === "Published" ? "当前发布流程" : "当前流程草稿"}
        </span>
        <Link className="text-button" to={route("F02")}>
          返回编排
        </Link>
      </div>
      <div className="studio-config-grid section-space">
        <section className="panel panel-pad">
          {save.error && <ErrorPanel error={save.error} />}
          <TriggerForm
            key={
              selected
                ? `${release?.version}:${selected.name}:published`
                : `${application.version}:${editing ?? ""}`
            }
            draft={draft}
            credentials={formCredentials}
            disabled={selected !== null || !editable || save.isPending}
            save={save.mutate}
            status={
              save.isPending
                ? "正在保存当前流程配置"
                : selected
                  ? `发布版本 ${release?.version} · 只读`
                  : !editable
                    ? "当前应用配置只读"
                    : drafts.length
                      ? `已保存至应用版本 ${application.version}`
                      : "尚未保存当前流程配置"
            }
          />
        </section>
        <section className="panel panel-pad">
          <div className="panel-head">
            <h2>当前流程配置</h2>
          </div>
          <dl className="facts">
            <div>
              <dt>流程</dt>
              <dd>{application.name}</dd>
            </div>
            <div>
              <dt>范围</dt>
              <dd>{app}</dd>
            </div>
            <div>
              <dt>状态</dt>
              <dd>
                {release
                  ? `生效版本 ${release.version}`
                  : hasRelease
                    ? published.isError
                      ? "读取生效版本失败"
                      : "正在读取生效版本"
                    : "尚无生效版本"}
              </dd>
            </div>
            <div>
              <dt>凭证</dt>
              <dd>仅保存企业凭证引用</dd>
            </div>
          </dl>
          <Link className="button" to={route("F07")}>
            发布核查
          </Link>
        </section>
      </div>
      {hasRelease && published.error && <ErrorPanel error={published.error} />}
      {(pending.length > 0 || fixed.length > 0) && (
        <section className="panel panel-pad section-space">
          <div className="panel-head">
            <h2>已登记配置</h2>
            {editable &&
              selected &&
              drafts.some((item) => item.name === selected.name) && (
                <button
                  className="button"
                  type="button"
                  disabled={save.isPending}
                  onClick={() => {
                    setEditing(selected.name);
                    setSelectedRelease(null);
                  }}
                >
                  编辑草稿
                </button>
              )}
            {editable && (editing || selected) && (
              <button
                className="button"
                type="button"
                disabled={save.isPending}
                onClick={() => {
                  setEditing(null);
                  setSelectedRelease(null);
                }}
              >
                新增触发器
              </button>
            )}
          </div>
          <div className="table-wrap">
            <table aria-label="已登记配置">
              <thead>
                <tr>
                  <th>触发器</th>
                  <th>类型</th>
                  <th>下次执行</th>
                  <th>最近结果</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                {pending.map((item) => (
                  <tr key={`draft:${item.name}`}>
                    <td>
                      <button
                        className="text-button"
                        type="button"
                        onClick={() => {
                          setSelectedRelease(null);
                          setEditing(item.name);
                        }}
                        disabled={save.isPending}
                      >
                        {item.name}
                      </button>
                    </td>
                    <td>{kinds[item.kind]}</td>
                    <td>待发布</td>
                    <td>暂无运行</td>
                    <td>{item.enabled ? "启用" : "停用"}</td>
                  </tr>
                ))}
                {fixed.map((item) => (
                  <tr key={`published:${item.name}`}>
                    <td>
                      <button
                        className="text-button"
                        type="button"
                        onClick={() => {
                          setEditing(null);
                          setSelectedRelease(item.name);
                        }}
                        disabled={save.isPending}
                      >
                        {item.name}
                      </button>
                    </td>
                    <td>{kinds[item.kind]}</td>
                    <td>见运行记录</td>
                    <td>见运行记录</td>
                    <td>{item.enabled ? "已发布 · 启用" : "已发布 · 停用"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      <WorkflowConfigurationBoundary
        application={application}
        historyUrl={route("F10")}
      />
      <PublishedTriggers api={api} applicationId={app} />
    </>
  );
}

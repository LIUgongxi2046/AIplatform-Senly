import { useRef } from "react";
import type { FormEvent, ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type {
  ApplicationView,
  ChatflowFeatures,
  WorkflowMode,
} from "@senly/contracts/catalog";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import { PageHead } from "../../shell/ShellChrome";
import { WorkflowConfigurationBoundary } from "./WorkflowConfigurationBoundary";
import { readApplication, updateApplication } from "./api";

const defaults: ChatflowFeatures = {
  opening_message: "你好，我是 Senly。今天需要处理什么工作？",
  suggested_questions: ["查询门店库存", "生成经营日报"],
  follow_up_questions: true,
  voice_input: true,
  voice_output: false,
  file_upload: true,
  file_types: ["PDF", "DOCX", "XLSX", "PNG"],
  max_files: 5,
  show_citations: true,
  moderation: "KEYWORDS",
  moderation_notice: "当前内容需要人工复核",
  annotated_replies: true,
  match_threshold: 0.9,
  alternative_answers: false,
};

const toggles = [
  ["true", "开启"],
  ["false", "关闭"],
] as const;
const options = {
  kind: [
    ["Chatflow", "Chatflow"],
    ["Workflow", "Workflow"],
  ],
  follow_up_questions: toggles,
  voice_input: toggles,
  voice_output: [toggles[1], toggles[0]],
  file_upload: [
    ["true", "允许"],
    ["false", "禁用"],
  ],
  show_citations: toggles,
  moderation: [
    ["KEYWORDS", "关键词"],
    ["CUSTOM_API", "自定义接口"],
    ["MODERATION", "Moderation"],
  ],
  annotated_replies: toggles,
  alternative_answers: [toggles[1], toggles[0]],
} as const;

const fields: readonly (readonly [keyof ChatflowFeatures | "kind", string])[] =
  [
    ["kind", "应用类型"],
    ["opening_message", "开场白"],
    ["suggested_questions", "建议问题"],
    ["follow_up_questions", "后续问题"],
    ["voice_input", "语音输入"],
    ["voice_output", "语音输出"],
    ["file_upload", "文件上传"],
    ["file_types", "文件类型"],
    ["max_files", "文件数量"],
    ["show_citations", "引用显示"],
    ["moderation", "内容审核"],
    ["moderation_notice", "审核提示"],
    ["annotated_replies", "标注回复"],
    ["match_threshold", "匹配阈值"],
    ["alternative_answers", "生成备选答案"],
  ];

function SettingsField({
  field,
  label,
  value,
  disabled,
}: {
  field: keyof ChatflowFeatures | "kind";
  label: string;
  value: string;
  disabled: boolean;
}) {
  if (field in options) {
    return (
      <select
        name={field}
        aria-label={label}
        defaultValue={value}
        disabled={disabled}
      >
        {options[field as keyof typeof options].map(([option, label]) => (
          <option key={option} value={option}>
            {label}
          </option>
        ))}
      </select>
    );
  }
  if (field === "suggested_questions" || value.length > 70) {
    return (
      <textarea
        name={field}
        aria-label={label}
        rows={4}
        defaultValue={value}
        disabled={disabled}
        required={field !== "suggested_questions"}
      />
    );
  }
  return (
    <input
      name={field}
      aria-label={label}
      defaultValue={value}
      disabled={disabled}
      required
      pattern={
        field === "max_files"
          ? "[0-9]+"
          : field === "match_threshold"
            ? "[0-9]+(?:\\.[0-9]+)?"
            : undefined
      }
      inputMode={
        field === "max_files"
          ? "numeric"
          : field === "match_threshold"
            ? "decimal"
            : undefined
      }
    />
  );
}

export default function WorkflowFeaturesWorkbench({
  application,
  editable,
  navigationBar,
  projectId,
  route,
  screen,
}: {
  application: ApplicationView;
  editable: boolean;
  navigationBar: ReactNode;
  projectId: string;
  route: (id: string) => string;
  screen: ScreenProps;
}) {
  const { api, context, navigation } = screen;
  const client = useQueryClient();
  const command = useRef<{ signature: string; key: string } | null>(null);
  const app = application.application_id;
  const stored = application.definition.chatflow_features;
  const values = { ...(stored ?? defaults), kind: application.definition.kind };
  const save = useMutation({
    mutationFn: async (input: FormData) => {
      const value = (field: string) => String(input.get(field) ?? "").trim();
      const [firstFileType, ...moreFileTypes] = value("file_types")
        .split(",")
        .map((item) => item.trim().toUpperCase());
      if (!firstFileType) throw new Error("请填写文件类型");
      const features: ChatflowFeatures = {
        opening_message: value("opening_message"),
        suggested_questions: value("suggested_questions")
          .split(/\r?\n/)
          .map((line) => line.trim())
          .filter(Boolean),
        follow_up_questions: value("follow_up_questions") === "true",
        voice_input: value("voice_input") === "true",
        voice_output: value("voice_output") === "true",
        file_upload: value("file_upload") === "true",
        file_types: [firstFileType, ...moreFileTypes],
        max_files: Number(value("max_files")),
        show_citations: value("show_citations") === "true",
        moderation: value("moderation") as ChatflowFeatures["moderation"],
        moderation_notice: value("moderation_notice"),
        annotated_replies: value("annotated_replies") === "true",
        match_threshold: Number(value("match_threshold")),
        alternative_answers: value("alternative_answers") === "true",
      };
      const definition = {
        ...application.definition,
        kind: value("kind") as WorkflowMode,
        chatflow_features: features,
      };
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

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (editable && !save.isPending)
      save.mutate(new FormData(event.currentTarget));
  }

  return (
    <>
      <PageHead
        title="Chatflow 功能"
        breadcrumb={navigation?.breadcrumb ?? []}
      />
      {navigationBar}
      <div className="state-strip">
        <strong>{application.name}</strong>
        <span>{app}</span>
        <span className="pill">当前流程草稿</span>
        <Link className="text-button" to={route("F02")}>
          返回编排
        </Link>
      </div>
      <div className="studio-config-grid section-space">
        <section className="panel panel-pad">
          <form
            id="platform-workflow-settings"
            key={application.version}
            onSubmit={submit}
          >
            {save.error && <ErrorPanel error={save.error} />}
            <div className="form-grid">
              {fields.map(([field, label]) => {
                const value = values[field];
                return (
                  <label className="field" key={field}>
                    {label}
                    <SettingsField
                      field={field}
                      label={label}
                      disabled={!editable || save.isPending}
                      value={
                        Array.isArray(value)
                          ? value.join(
                              field === "suggested_questions" ? "\n" : ",",
                            )
                          : String(value)
                      }
                    />
                  </label>
                );
              })}
            </div>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={!editable || save.isPending}
              >
                保存应用功能
              </button>
              <span role="status">
                {save.isPending
                  ? "正在保存当前流程配置"
                  : !editable
                    ? "当前应用配置只读"
                    : stored
                      ? `已保存至应用版本 ${application.version}`
                      : "尚未保存当前流程配置"}
              </span>
            </div>
          </form>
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
              <dd>随应用包固定版本</dd>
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
      <WorkflowConfigurationBoundary
        application={application}
        historyUrl={route("F10")}
      />
    </>
  );
}

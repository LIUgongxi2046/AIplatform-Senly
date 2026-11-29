import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ContextProfilePatchInput } from "@senly/contracts/assets";
import type {
  FieldEntry,
  FieldValue,
  ScreenDefinition,
} from "../../components/screen";
import { FormScreen } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { pages } from "./page-meta";
import type { ScreenProps } from "../../app/SenlyApplication";
import { getContextProfile, getSkill, updateContextProfile } from "./api";
import { label } from "./labels";

const page = pages.S03;
if (!page) throw new Error("页面目录缺少S03");

const screen: ScreenDefinition = {
  screen_id: "S03",
  title: page.page_name,
  module: page.module,
  layout: "form",
  fields: [],
  sections: [],
  primary_action: "保存配置草稿",
  role: page.checked_role,
};

function nav(skillId: string) {
  const suffix = "?skill=" + encodeURIComponent(skillId);
  return [
    { id: "S02", label: "技能说明", href: "#/S02" + suffix },
    { id: "S03", label: "上下文与依赖", href: "#/S03" + suffix },
    { id: "S04", label: "依赖校验", href: "#/S04" + suffix },
    { id: "S05", label: "输出模板", href: "#/S05" + suffix },
    { id: "S06", label: "版本与导出", href: "#/S06" + suffix },
  ];
}

export default function ContextConfigPage({ api, context, params }: ScreenProps) {
  const skill_id = params.get("skill") ?? "";
  const navigate = useNavigate();
  const skill = useQuery({
    queryKey: resourceKey(context, "skill", { skill_id }),
    queryFn: ({ signal }) => getSkill(api, skill_id, null, signal),
    enabled: skill_id.length > 0,
  });
  const profile_id = skill.data?.definition.context_profile_ref ?? "";
  const profile = useQuery({
    queryKey: resourceKey(context, "context-profile", { profile_id }),
    queryFn: ({ signal }) => getContextProfile(api, profile_id, null, signal),
    enabled: profile_id.length > 0,
  });
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const fields: FieldEntry[] = useMemo(() => {
    if (!profile.data) return [];
    const definition = profile.data.definition;
    return [
      { name: "上下文用途", value: edits["上下文用途"] ?? definition.purpose },
      {
        name: "可使用岗位（逗号分隔）",
        value: edits["可使用岗位（逗号分隔）"] ?? definition.allowed_roles.join("，"),
      },
      {
        name: "组织与资源范围",
        value: edits["组织与资源范围"] ?? definition.access_scope_ref,
      },
      {
        name: "保留策略编号",
        value: edits["保留策略编号"] ?? definition.retention_policy_id,
      },
      {
        name: "最大上下文 Token",
        value: edits["最大上下文 Token"] ?? String(definition.max_context_tokens),
      },
      {
        name: "输出预留 Token",
        value: edits["输出预留 Token"] ?? String(definition.output_reserved_tokens),
      },
      {
        name: "来源使用规则",
        value: edits["来源使用规则"] ?? "使用同一提交的变更和检查证据，不把其他分支结果混入本次审查",
      },
      {
        name: "保存与引用规则",
        value: edits["保存与引用规则"] ?? "审查记录保留 180 天，引用固定提交与流水线编号",
      },
    ];
  }, [profile.data, edits]);
  const save = useMutation({
    mutationFn: async (values: FieldEntry[]) => {
      if (!profile.data) throw new Error("当前 Skill 没有可用的上下文配置");
      const original = profile.data.definition;
      const text = (name: string) =>
        String(values.find((field) => field.name === name)?.value ?? "").trim();
      const body: ContextProfilePatchInput = {
        name: profile.data.name,
        definition: {
          ...original,
          purpose: text("上下文用途"),
          allowed_roles: text("可使用岗位（逗号分隔）")
            .split(/[,，]/)
            .map((item) => item.trim())
            .filter((item) => item.length > 0) as [string, ...string[]],
          access_scope_ref: text("组织与资源范围"),
          retention_policy_id: text("保留策略编号"),
          max_context_tokens: Number(text("最大上下文 Token")),
          output_reserved_tokens: Number(text("输出预留 Token")),
        },
      };
      return updateContextProfile(
        api,
        profile.data.profile_id,
        body,
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: (value) => {
      setError(null);
      setMessage("已保存配置草稿 v" + value.revision);
      setEdits({});
      void profile.refetch();
    },
    onError: (failure: unknown) => {
      setMessage(null);
      setError(failure);
    },
  });
  if (skill_id.length === 0)
    return (
      <StatusPanel state="error">
        <p>缺少 Skill 标识，请从 Skills 资产进入</p>
      </StatusPanel>
    );
  if (skill.isLoading) return <StatusPanel state="loading" />;
  if (skill.isError) return <ErrorPanel error={skill.error} />;
  if (profile_id.length === 0)
    return (
      <StatusPanel state="waiting">
        <p>当前 Skill 没有绑定上下文配置，依赖缺失</p>
        <Link to={`/S02?skill=${encodeURIComponent(skill_id)}`}>返回技能说明</Link>
      </StatusPanel>
    );
  if (profile.isLoading) return <StatusPanel state="loading" />;
  if (profile.isError) return <ErrorPanel error={profile.error} />;
  if (!profile.data) return <StatusPanel state="empty" />;
  return (
    <>
      <FormScreen
        screen={screen}
        parent={{ id: "S02", label: "技能说明", href: "#/S02?skill=" + encodeURIComponent(skill_id) }}
        sections={nav(skill_id)}
        currentSection="S03"
        fields={fields}
        onFieldChange={(name: string, value: FieldValue) =>
          setEdits((current) => ({ ...current, [name]: String(value) }))
        }
        onSubmit={() => save.mutate(fields)}
        onCancel={() => navigate(`/S02?skill=${encodeURIComponent(skill_id)}`)}
        operator={context.principal_id}
        updatedAt={profile.data.updated_at}
        objectTitle={profile.data.name}
        related={nav(skill_id)}
      />
      {message !== null && <StatusPanel state="waiting">{message}</StatusPanel>}
      {error !== null && <ErrorPanel error={error} />}
      <p className="caption">
        当前发布版本 {label(profile.data.status)} · 保存后通过独立读取核验版本 {profile.data.revision}
      </p>
    </>
  );
}

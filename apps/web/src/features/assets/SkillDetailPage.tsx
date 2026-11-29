import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type {
  ContextProfileCreateInput,
  SkillCreateInput,
  SkillDefinition,
} from "@senly/contracts/assets";
import type {
  FieldEntry,
  FieldValue,
  ScreenDefinition,
  SectionItem,
} from "../../components/screen";
import { DetailScreen, FormScreen, Panel } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { pages } from "./page-meta";
import type { ScreenProps } from "../../app/SenlyApplication";
import { createContextProfile, createSkill, getSkill, getSkillPackage } from "./api";
import { label, shortId } from "./labels";

const page = pages.S02;
if (!page) throw new Error("页面目录缺少S02");

const screen: ScreenDefinition = {
  screen_id: "S02",
  title: page.page_name,
  module: page.module,
  layout: "detail",
  fields: [],
  sections: [],
  primary_action: "保存定义",
  role: page.checked_role,
};

function sections(skillId: string): SectionItem[] {
  const suffix = "?skill=" + encodeURIComponent(skillId);
  return [
    { id: "S02", label: "技能说明", href: "#/S02" + suffix },
    { id: "S03", label: "上下文与依赖", href: "#/S03" + suffix },
    { id: "S04", label: "依赖校验", href: "#/S04" + suffix },
    { id: "S05", label: "输出模板", href: "#/S05" + suffix },
    { id: "S06", label: "版本与导出", href: "#/S06" + suffix },
  ];
}

function definition(purpose: string, contextProfileRef: string): SkillDefinition {
  const id = () => crypto.randomUUID();
  return {
    purpose,
    allowed_roles: ["研发工程师"],
    instruction_ref: id(),
    input_schema_ref: id(),
    output_schema_ref: id(),
    precondition_ref: id(),
    workflow_ref: id(),
    human_decision_ref: id(),
    tool_versions: [],
    model_versions: [],
    knowledge_manifest: null,
    context_profile_ref: contextProfileRef,
    required_permissions: [],
    budget_scope_id: id(),
    completion_rule: id(),
    exception_rule_ref: id(),
    output_template_ref: id(),
    supporting_files: [],
    business_evidence_refs: [],
    sample_refs: [],
  };
}

export default function SkillDetailPage({ api, context, params }: ScreenProps) {
  const skill_id = params.get("skill") ?? "";
  const revision = params.get("revision") ?? params.get("version");
  const skill = useQuery({
    queryKey: resourceKey(context, "skill", { skill_id, revision }),
    queryFn: ({ signal }) => getSkill(api, skill_id, revision, signal),
    enabled: skill_id.length > 0,
  });
  const packageQuery = useQuery({
    queryKey: resourceKey(context, "skill-package", { skill_id, revision }),
    queryFn: ({ signal }) => getSkillPackage(api, skill_id, signal, revision),
    enabled: skill_id.length > 0 && skill.data !== undefined,
  });
  if (skill_id.length === 0) return <CreateSkill api={api} context={context} />;
  if (skill.isLoading) return <StatusPanel state="loading" />;
  if (skill.isError) return <ErrorPanel error={skill.error} onRead={skill.refetch} />;
  if (!skill.data) return <StatusPanel state="empty" />;
  const value = skill.data;
  const files = packageQuery.data?.files ?? [];
  const markdown = files.find((item) => item.path === "SKILL.md")?.content;
  const nav = sections(skill_id);
  return (
    <>
      <DetailScreen
        screen={{ ...screen, title: value.name, primary_action: "编辑说明" }}
        parent={{ id: "S01", label: "Skills 资产", href: "#/S01" }}
        sections={nav}
        currentSection="S02"
        actions={
          <div className="actions">
            <Link className="button" to={`/S03?skill=${encodeURIComponent(skill_id)}`}>
              上下文与依赖
            </Link>
            <Link className="button" to={`/S04?skill=${encodeURIComponent(skill_id)}`}>
              依赖校验
            </Link>
            <Link className="button primary" to={`/S06?skill=${encodeURIComponent(skill_id)}`}>
              版本与导出
            </Link>
          </div>
        }
        fields={[
          { name: "用途", value: value.definition.purpose },
          { name: "负责人", value: value.owner_id },
          { name: "版本", value: "v" + value.revision },
          { name: "状态", value: label(value.status) },
          { name: "允许岗位", value: value.definition.allowed_roles.join("，") },
          { name: "固定依赖", value: String(value.definition.tool_versions.length) },
          { name: "上下文配置", value: shortId(value.definition.context_profile_ref) },
          { name: "验收要点", value: value.definition.business_evidence_refs.join("；") || "尚未登记" },
        ]}
        document={{
          tag: "SKILL.md",
          title: value.name,
          body: packageQuery.isLoading ? <StatusPanel state="loading" title="正在读取技能说明" />
            : packageQuery.isError ? <ErrorPanel error={packageQuery.error} onRead={packageQuery.refetch} />
            : markdown ? <pre>{markdown}</pre> : <p>资产包缺少 SKILL.md</p>,
        }}
        related={nav}
      />
      {packageQuery.data && (
        <div className="section-space">
          <Panel title="配套文件">
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">文件</th>
                    <th scope="col">类型</th>
                    <th scope="col">大小</th>
                  </tr>
                </thead>
                <tbody>
                  {files.map((file) => (
                    <tr key={file.path}>
                      <td>{file.path}</td>
                      <td>{file.media_type}</td>
                      <td>{file.byte_length}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      )}
    </>
  );
}

function CreateSkill({
  api,
  context,
}: Pick<ScreenProps, "api" | "context">) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [fields, setFields] = useState<FieldEntry[]>([
    { name: "Skill 名称", value: "" },
    { name: "用途", value: "" },
  ]);
  const [error, setError] = useState<unknown>(null);
  const create = useMutation({
    mutationFn: async () => {
      const name = String(fields[0]?.value ?? "").trim();
      const purpose = String(fields[1]?.value ?? "").trim();
      if (name.length === 0 || purpose.length === 0)
        throw new Error("请填写 Skill 名称与用途");
      const profileBody: ContextProfileCreateInput = {
        name: name + " 上下文",
        owner_id: context.principal_id,
        revision: "1",
        import_ref: null,
        definition: {
          purpose,
          allowed_roles: ["研发工程师"],
          access_scope_ref: crypto.randomUUID(),
          resource_versions: [],
          source_use_policy_ref: crypto.randomUUID(),
          freshness_policy_ref: crypto.randomUUID(),
          retention_policy_id: crypto.randomUUID(),
          citation_policy_ref: crypto.randomUUID(),
          sensitive_policy_ref: crypto.randomUUID(),
          task_state_policy_ref: crypto.randomUUID(),
          memory_policy_ref: null,
          budget_scope_id: crypto.randomUUID(),
          max_context_tokens: 32000,
          output_reserved_tokens: 4000,
        },
      };
      const profile = await createContextProfile(
        api,
        { ...profileBody, name: name + " 上下文" },
        crypto.randomUUID(),
        new AbortController().signal,
      );
      const body: SkillCreateInput = {
        name,
        owner_id: context.principal_id,
        revision: "1",
        definition: definition(purpose, profile.profile_id),
        import_ref: null,
      };
      return createSkill(api, body, crypto.randomUUID(), new AbortController().signal);
    },
    onSuccess: (value) => {
      void client.invalidateQueries({ queryKey: resourceKey(context, "skills") });
      navigate(`/S02?skill=${encodeURIComponent(value.skill_id)}`);
    },
    onError: (failure: unknown) => setError(failure),
  });
  return (
    <>
      <FormScreen
        screen={{
          ...screen,
          title: "新建 Skill",
          primary_action: "保存定义",
        }}
        parent={{ id: "S01", label: "Skills 资产", href: "#/S01" }}
        sections={[{ id: "S02", label: "技能说明" }]}
        fields={fields}
        onFieldChange={(name: string, value: FieldValue) =>
          setFields((current) =>
            current.map((field) => (field.name === name ? { ...field, value } : field)),
          )
        }
        onSubmit={() => { if (!create.isPending) create.mutate(); }}
        submitting={create.isPending}
        onCancel={() => navigate("/S01")}
        operator={context.principal_id}
        updatedAt="尚未保存"
        objectTitle="新建 Skill"
        related={[{ id: "S01", label: "Skills 资产" }]}
      />
      {error !== null && <ErrorPanel error={error} />}
    </>
  );
}

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { AssetValidationView } from "@senly/contracts/catalog";
import type { ScreenDefinition } from "../../components/screen";
import { DetailScreen } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import { resourceKey } from "../../app/context";
import { pages } from "./page-meta";
import type { ScreenProps } from "../../app/SenlyApplication";
import { checkSkillDependencies, getSkill } from "./api";
import { label, shortId } from "./labels";

const page = pages.S04;
if (!page) throw new Error("页面目录缺少S04");

const screen: ScreenDefinition = {
  screen_id: "S04",
  title: page.page_name,
  module: page.module,
  layout: "review",
  fields: [],
  sections: [],
  primary_action: "校验当前版本",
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

export default function DependencyCheckPage({ api, context, params }: ScreenProps) {
  const skill_id = params.get("skill") ?? "";
  const [validation, setValidation] = useState<AssetValidationView | null>(null);
  const [error, setError] = useState<unknown>(null);
  const skill = useQuery({
    queryKey: resourceKey(context, "skill", { skill_id }),
    queryFn: ({ signal }) => getSkill(api, skill_id, null, signal),
    enabled: skill_id.length > 0,
  });
  const check = useMutation({
    mutationFn: () => {
      if (!skill.data) throw new Error("当前 Skill 尚未读取");
      return checkSkillDependencies(
        api,
        skill.data.skill_id,
        skill.data.version,
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: (value) => {
      setValidation(value);
      setError(null);
    },
    onError: (failure: unknown) => {
      setValidation(null);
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
  if (!skill.data) return <StatusPanel state="empty" />;
  const definition = skill.data.definition;
  const rows = [
    ...definition.tool_versions.map((item) => ({ category: "工具", ...item })),
    ...definition.model_versions.map((item) => ({ category: "模型", ...item })),
    {
      category: "上下文",
      resource_id: definition.context_profile_ref,
      version: "1",
    },
    ...(definition.knowledge_manifest === null
      ? []
      : [{ category: "知识", resource_id: definition.knowledge_manifest, version: "1" }]),
  ];
  const missing = error instanceof ApiError && error.status === 409;
  return (
    <>
      <DetailScreen
        screen={screen}
        parent={{
          id: "S02",
          label: "技能说明",
          href: "#/S02?skill=" + encodeURIComponent(skill_id),
        }}
        sections={nav(skill_id)}
        currentSection="S04"
        actions={
          <button
            type="button"
            className="button primary"
            disabled={check.isPending}
            onClick={() => check.mutate()}
          >
            {check.isPending ? "正在校验" : "校验当前版本"}
          </button>
        }
        fields={[
          { name: "当前版本", value: "v" + skill.data.revision },
          { name: "状态", value: label(skill.data.status) },
          { name: "固定依赖", value: String(rows.length) },
          {
            name: "最近校验",
            value: validation ? validation.created_at : "尚未校验",
          },
          {
            name: "校验结果",
            value: validation ? "已通过" : missing ? "缺依赖" : "未校验",
          },
          {
            name: "校验项",
            value: validation ? validation.checks.join(" · ") : "JSON_SCHEMA · CONTENT_DIGEST · CURRENT_DEPENDENCIES",
          },
        ]}
        document={{
          tag: "依赖清单",
          title: "固定依赖与登记定位",
          body: (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">类别</th>
                    <th scope="col">资产</th>
                    <th scope="col">固定版本</th>
                    <th scope="col">状态</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((item) => (
                    <tr key={item.category + item.resource_id}>
                      <td>{item.category}</td>
                      <td>{shortId(item.resource_id)}</td>
                      <td>v{item.version}</td>
                      <td>{validation ? "已通过" : "待校验"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ),
        }}
        related={[
          { id: "S02", label: "返回技能说明", href: "#/S02?skill=" + encodeURIComponent(skill_id) },
          { id: "S06", label: "版本与导出", href: "#/S06?skill=" + encodeURIComponent(skill_id) },
        ]}
      />
      {missing && (
        <StatusPanel state="waiting">
          <p>依赖缺失：固定工具、模型或上下文尚未发布，当前版本不能发布或试运行。</p>
          <Link to={`/S03?skill=${encodeURIComponent(skill_id)}`}>检查上下文与依赖</Link>
        </StatusPanel>
      )}
      {error !== null && !missing && <ErrorPanel error={error} />}
      {validation && (
        <p role="status">
          校验通过：v{skill.data.revision} 的固定依赖与正文摘要一致
        </p>
      )}
    </>
  );
}

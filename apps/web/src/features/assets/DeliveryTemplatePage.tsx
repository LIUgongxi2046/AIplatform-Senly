import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { FieldEntry, FieldValue, ScreenDefinition } from "../../components/screen";
import { FormScreen } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { pages } from "./page-meta";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  exportSkill,
  getSkill,
  getSkillPackage,
  listSkillVersions,
  saveDownload,
  saveSkillTemplate,
} from "./api";

const page = pages.S05;
if (!page) throw new Error("页面目录缺少S05");

const screen: ScreenDefinition = {
  screen_id: "S05",
  title: page.page_name,
  module: page.module,
  layout: "editor",
  fields: [],
  sections: [],
  primary_action: "保存模板草稿",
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

export default function DeliveryTemplatePage({ api, context, params }: ScreenProps) {
  const skill_id = params.get("skill") ?? "";
  const navigate = useNavigate();
  const skill = useQuery({
    queryKey: resourceKey(context, "skill", { skill_id }),
    queryFn: ({ signal }) => getSkill(api, skill_id, null, signal),
    enabled: skill_id.length > 0,
  });
  const packageQuery = useQuery({
    queryKey: resourceKey(context, "skill-package", { skill_id }),
    queryFn: ({ signal }) => getSkillPackage(api, skill_id, signal),
    enabled: skill_id.length > 0 && skill.data !== undefined,
  });
  const versions = useQuery({
    queryKey: resourceKey(context, "skill-versions", { skill_id }),
    queryFn: ({ signal }) => listSkillVersions(api, skill_id, signal),
    enabled: skill_id.length > 0 && skill.data !== undefined,
  });
  const published = versions.data?.items.find((item) => item.status === "Published");
  const publishedVersion = published
    ? `v${published.revision}`
    : versions.isError ? "读取失败" : versions.isPending ? "读取中" : "暂无";
  const template = packageQuery.data?.files.find(
    (item) => item.path === "templates/result.md",
  )?.content;
  const result = packageQuery.data?.files.find(
    (item) => item.path === "examples/output.json",
  )?.content;
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [exporting, setExporting] = useState<string | null>(null);
  const [exportError, setExportError] = useState<unknown>(null);
  const fields: FieldEntry[] = useMemo(
    () => [
      {
        name: "结果模板 Markdown",
        value: edits["结果模板 Markdown"] ?? template ?? "# {{merge_request}} 代码审查\n",
      },
      {
        name: "填充结果",
        value: edits["填充结果"] ?? result ?? "当前版本尚未登记填充结果。",
      },
    ],
    [edits, template, result],
  );
  const save = useMutation({
    mutationFn: (values: FieldEntry[]) => {
      const content = String(values[0]?.value ?? "");
      const filled = String(values[1]?.value ?? "");
      return saveSkillTemplate(
        api,
        skill_id,
        content,
        filled,
        new AbortController().signal,
      );
    },
    onSuccess: (value) => {
      setMessage("已保存模板草稿，文件数 " + value.files.length);
      setError(null);
      setEdits({});
      void packageQuery.refetch();
      void skill.refetch();
      void versions.refetch();
    },
    onError: (failure: unknown) => {
      setError(failure);
      setMessage(null);
    },
  });
  const download = async (format: "TEMPLATE_MD" | "RESULT_MD") => {
    if (!packageQuery.data) return;
    setExporting(format);
    setExportError(null);
    try {
      const response = await exportSkill(
        api,
        skill_id,
        packageQuery.data.version,
        format,
        "FR31交付模板",
        new AbortController().signal,
      );
      await saveDownload(
        response,
        format === "TEMPLATE_MD" ? "templates-result.md" : "result.md",
      );
    } catch (failure) {
      setExportError(failure);
    } finally {
      setExporting(null);
    }
  };
  if (skill_id.length === 0)
    return (
      <StatusPanel state="error">
        <p>缺少 Skill 标识，请从 Skills 资产进入</p>
      </StatusPanel>
    );
  if (skill.isPending || (skill.data && packageQuery.isPending))
    return <StatusPanel state="loading" />;
  if (skill.isError) return <ErrorPanel error={skill.error} />;
  if (packageQuery.isError) return <ErrorPanel error={packageQuery.error} />;
  return (
    <>
      <FormScreen
        screen={screen}
        parent={{
          id: "S02",
          label: "技能说明",
          href: "#/S02?skill=" + encodeURIComponent(skill_id),
        }}
        sections={nav(skill_id)}
        currentSection="S05"
        fields={fields}
        onFieldChange={(name: string, value: FieldValue) =>
          setEdits((current) => ({ ...current, [name]: String(value) }))
        }
        onSubmit={() => save.mutate(fields)}
        onCancel={() => navigate(`/S02?skill=${encodeURIComponent(skill_id)}`)}
        operator={context.principal_id}
        updatedAt={packageQuery.data?.files[0]?.byte_length ?? "尚未保存"}
        objectTitle={skill.data?.name ?? "交付模板"}
        upload={
          <div className="form-actions">
            <button
              type="button"
              className="button"
              disabled={exporting !== null}
              onClick={() => void download("TEMPLATE_MD")}
            >
              {exporting === "TEMPLATE_MD" ? "导出模板中" : "下载模板"}
            </button>
            <button
              type="button"
              className="button"
              disabled={exporting !== null}
              onClick={() => void download("RESULT_MD")}
            >
              {exporting === "RESULT_MD" ? "导出结果中" : "下载结果"}
            </button>
          </div>
        }
        related={nav(skill_id)}
      />
      <p className="caption">
        结果模板 templates/result.md · 版本 v{packageQuery.data?.version ?? "尚未提供"} ·
        当前发布 {publishedVersion}
      </p>
      {versions.isError && <ErrorPanel error={versions.error} />}
      {message !== null && <StatusPanel state="waiting">{message}</StatusPanel>}
      {error !== null && <ErrorPanel error={error} />}
      {exportError !== null && <ErrorPanel error={exportError} />}
    </>
  );
}

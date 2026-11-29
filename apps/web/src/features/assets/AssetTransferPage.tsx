import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { SkillPackage } from "@senly/contracts/assets";
import type { ScreenDefinition } from "../../components/screen";
import { DetailScreen } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { pages } from "./page-meta";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  exportSkill,
  getSkill,
  getSkillPackage,
  importSkill,
  listSkillVersions,
  saveDownload,
} from "./api";
import { label, shortId } from "./labels";

const page = pages.S06;
if (!page) throw new Error("页面目录缺少S06");

const screen: ScreenDefinition = {
  screen_id: "S06",
  title: page.page_name,
  module: page.module,
  layout: "report",
  fields: [],
  sections: [],
  primary_action: "下载完整资产包",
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

export default function AssetTransferPage({ api, context, params }: ScreenProps) {
  const skill_id = params.get("skill") ?? "";
  const navigate = useNavigate();
  const [exporting, setExporting] = useState<string | null>(null);
  const [exportError, setExportError] = useState<unknown>(null);
  const [importError, setImportError] = useState<unknown>(null);
  const [importing, setImporting] = useState(false);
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
  const download = async (format: "JSON_PACKAGE" | "SKILL_MD") => {
    if (!packageQuery.data) return;
    setExporting(format);
    setExportError(null);
    try {
      const response = await exportSkill(
        api,
        skill_id,
        packageQuery.data.version,
        format,
        "FR31资产导出",
        new AbortController().signal,
      );
      await saveDownload(
        response,
        format === "JSON_PACKAGE"
          ? "skill-package.json"
          : "SKILL.md",
      );
    } catch (failure) {
      setExportError(failure);
    } finally {
      setExporting(null);
    }
  };
  const upload = async (file: File) => {
    setImporting(true);
    setImportError(null);
    try {
      const parsed = JSON.parse(await file.text()) as SkillPackage;
      const value = await importSkill(
        api,
        parsed,
        crypto.randomUUID(),
        new AbortController().signal,
      );
      navigate(`/S02?skill=${encodeURIComponent(value.skill_id)}`);
    } catch (failure) {
      setImportError(failure);
    } finally {
      setImporting(false);
    }
  };
  if (skill_id.length === 0)
    return (
      <StatusPanel state="error">
        <p>缺少 Skill 标识，请从 Skills 资产进入</p>
      </StatusPanel>
    );
  if (skill.isLoading || (skill.data && packageQuery.isLoading))
    return <StatusPanel state="loading" />;
  if (skill.isError) return <ErrorPanel error={skill.error} />;
  if (packageQuery.isError) return <ErrorPanel error={packageQuery.error} />;
  const files = packageQuery.data?.files ?? [];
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
        currentSection="S06"
        actions={
          <div className="actions">
            <button
              type="button"
              className="button primary"
              disabled={exporting !== null}
              onClick={() => void download("JSON_PACKAGE")}
            >
              {exporting === "JSON_PACKAGE" ? "导出进行中" : "下载完整资产包"}
            </button>
            <button
              type="button"
              className="button"
              disabled={exporting !== null}
              onClick={() => void download("SKILL_MD")}
            >
              {exporting === "SKILL_MD" ? "导出进行中" : "下载 SKILL.md"}
            </button>
            <label className="button">
              {importing ? "正在校验导入" : "选择资产文件"}
              <input
                type="file"
                accept="application/json,.json"
                hidden
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) void upload(file);
                }}
              />
            </label>
          </div>
        }
        fields={[
          { name: "资产名称", value: skill.data?.name ?? "尚未提供" },
          { name: "版本", value: "v" + (packageQuery.data?.version ?? "1") },
          { name: "状态", value: label(skill.data?.status) },
          { name: "文件", value: String(files.length) },
          {
            name: "导出结果",
            value:
              exporting !== null
                ? "导出进行中"
                : exportError === null
                  ? "可导出"
                  : "导出被拒绝",
          },
          {
            name: "导入规则",
            value: "先校验完整资产包，再创建独立草稿并保留原发布版本",
          },
        ]}
        document={{
          tag: "资产包",
          title: "版本记录与导出",
          body: (
            <>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">版本</th>
                      <th scope="col">状态</th>
                      <th scope="col">更新时间</th>
                      <th scope="col">摘要</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(versions.data?.items ?? []).map((item) => (
                      <tr key={item.asset_revision_id}>
                        <td>v{item.revision}</td>
                        <td>{label(item.status)}</td>
                        <td>{item.updated_at}</td>
                        <td>{shortId(item.checksum)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <h3>包含文件</h3>
              <ul>
                {files.map((file) => (
                  <li key={file.path}>
                    {file.path} · {file.media_type} · {file.byte_length} 字节
                  </li>
                ))}
              </ul>
            </>
          ),
        }}
        related={nav(skill_id)}
      />
      {exportError !== null && <ErrorPanel error={exportError} />}
      {importError !== null && <ErrorPanel error={importError} />}
      {exportError === null && importError === null && files.length === 0 && (
        <StatusPanel state="empty">
          <p>当前版本没有可导出的资产文件</p>
        </StatusPanel>
      )}
    </>
  );
}

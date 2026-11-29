import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import {
  FormScreen,
  type FieldEntry,
  type FieldValue,
  type ScreenDefinition,
} from "../../components/screen";
import {
  getQualityRule,
  getSource,
  idempotencyKey,
  listSources,
  saveQualityRule,
} from "./api";
import { FREQUENCY_OPTIONS, StateView, formatTime } from "./support";

const screen: ScreenDefinition = {
  screen_id: "N03",
  title: "更新与质量规则",
  module: "数据接入",
  layout: "form",
  fields: [],
  sections: [
    { id: "N01", label: "数据接入", href: "#N01" },
    { id: "N02", label: "连接配置", href: "#N02" },
    { id: "N03", label: "质量规则", href: "#N03" },
    { id: "N06", label: "来源依赖", href: "#N06" },
  ],
  primary_action: "保存规则",
  role: "数据人员",
};

function ageSeconds(label: string): number {
  const match = /^(\d+)\s*(秒|分钟|小时|天)$/.exec(label.trim());
  if (!match) throw new Error("时效阈值需要填写整数和时间单位，例如 10 分钟。");
  const value = Number(match[1]);
  const unit = match[2];
  if (unit === "秒") return value;
  if (unit === "分钟") return value * 60;
  if (unit === "小时") return value * 3600;
  return value * 86400;
}

export function QualityRulePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sourceId = params.get("source");
  const [draft, setDraft] = useState<Record<string, FieldValue>>({});
  const fallback = useQuery({
    queryKey: resourceKey(context, "data-sources-first", {}),
    queryFn: ({ signal }) => listSources(api, { limit: 1 }, signal),
    enabled: sourceId === null,
  });
  const resolvedId = sourceId ?? fallback.data?.items[0]?.source_id ?? null;
  const source = useQuery({
    queryKey: resourceKey(context, "data-source", { sourceId: resolvedId }),
    queryFn: ({ signal }) => getSource(api, resolvedId!, signal),
    enabled: resolvedId !== null,
  });
  const rule = useQuery({
    queryKey: resourceKey(context, "data-quality-rule", { sourceId: resolvedId }),
    queryFn: ({ signal }) => getQualityRule(api, resolvedId!, signal),
    enabled: resolvedId !== null,
  });
  const save = useMutation({
    mutationFn: (view: { version: string; body: Record<string, FieldValue> }) =>
      saveQualityRule(
        api,
        resolvedId!,
        {
          frequency: String(view.body["更新频率"] ?? ""),
          watermark_field: String(view.body["水位字段"] ?? ""),
          key_fields: String(view.body["关键字段"] ?? ""),
          null_ratio_limit: String(view.body["空值阈值"] ?? "0"),
          duplicate_ratio_limit: String(view.body["重复阈值"] ?? "0"),
          maximum_age_seconds: ageSeconds(String(view.body["时效阈值"] ?? "")),
          deletion_policy: String(view.body["删除处理"] ?? ""),
        },
        idempotencyKey("data-quality-rule"),
        view.version,
        new AbortController().signal,
      ),
    onSuccess: () => {
      setDraft({});
      void rule.refetch();
    },
  });
  if (sourceId === null && fallback.isLoading)
    return <StateView pending error={null}>{null}</StateView>;
  if (sourceId === null && fallback.error)
    return <ErrorPanel error={fallback.error} onRead={fallback.refetch} />;
  if (resolvedId === null)
    return (
      <StateView pending={false} error={null} empty>
        {null}
      </StateView>
    );
  if (source.isLoading || rule.isLoading)
    return <StateView pending error={null}>{null}</StateView>;
  if (source.data && rule.error instanceof ApiError && rule.error.status === 404) {
    return <StatusPanel state="empty">
      <p>{source.data.name} · {rule.error.envelope.message}</p>
      <a className="button" href="#/N01">选择其他数据来源</a>
    </StatusPanel>;
  }
  if (source.error || rule.error)
    return (
      <StateView pending={false} error={source.error ?? rule.error}>
        {null}
      </StateView>
    );
  if (!rule.data || !source.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const view = rule.data;
  const fields: FieldEntry[] = [
    { name: "数据来源", value: source.data.name },
    {
      name: "更新频率",
      value: [
        String(draft["更新频率"] ?? view.frequency),
        ...FREQUENCY_OPTIONS.map((option) => option.label).filter(
          (label) => label !== (draft["更新频率"] ?? view.frequency),
        ),
      ],
    },
    { name: "水位字段", value: draft["水位字段"] ?? view.watermark_field },
    { name: "关键字段", value: draft["关键字段"] ?? view.key_fields.join("+") },
    { name: "空值阈值", value: draft["空值阈值"] ?? view.null_ratio_limit },
    { name: "重复阈值", value: draft["重复阈值"] ?? view.duplicate_ratio_limit },
    { name: "时效阈值", value: draft["时效阈值"] ?? view.maximum_age_label },
    { name: "删除处理", value: draft["删除处理"] ?? view.deletion_policy },
  ];
  return (
    <FormScreen
      screen={screen}
      parent={{ id: "N01", label: "数据接入" }}
      sections={screen.sections}
      currentSection="N03"
      fields={fields}
      onFieldChange={(name, value) => setDraft((prev) => ({ ...prev, [name]: value }))}
      onSubmit={() => {
        if (save.isPending) return;
        const body = Object.fromEntries(fields.map(({ name, value }) => [name, Array.isArray(value) ? value[0] ?? "" : value]));
        save.mutate({ version: view.version, body });
      }}
      submitting={save.isPending}
      feedback={save.error ? <ErrorPanel error={save.error} operation="write" /> :
        save.isSuccess && rule.data?.version === save.data.version ? <p role="status">当前规则已保存</p> : null}
      onCancel={() => navigate("/N01")}
      operator={source.data.owner_name}
      updatedAt={formatTime(view.updated_at)}
      objectTitle={source.data.name}
    />
  );
}

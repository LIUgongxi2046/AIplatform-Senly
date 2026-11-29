import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ActionButton,
  FormScreen,
  type FieldEntry,
  type FieldValue,
  type ScreenDefinition,
} from "../../components/screen";
import {
  getSource,
  idempotencyKey,
  listSources,
  updateSource,
  validateSource,
} from "./api";
import { FREQUENCY_OPTIONS, KIND_OPTIONS, StateView, formatTime } from "./support";

const screen: ScreenDefinition = {
  screen_id: "N02",
  title: "连接配置",
  module: "数据接入",
  layout: "form",
  fields: [],
  sections: [
    { id: "N01", label: "数据接入", href: "#N01" },
    { id: "N02", label: "连接配置", href: "#N02" },
    { id: "N03", label: "质量规则", href: "#N03" },
    { id: "N06", label: "来源依赖", href: "#N06" },
  ],
  primary_action: "验证连接",
  role: "数据人员",
};

function kindLabel(value: string): string {
  return KIND_OPTIONS.find((option) => option.value === value)?.label ?? value;
}

function kindValue(label: string): string {
  return KIND_OPTIONS.find((option) => option.label === label)?.value ?? label;
}

export function ConnectionConfigPage({ context, api, params }: ScreenProps) {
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
  const validate = useMutation({
    mutationFn: () =>
      validateSource(api, resolvedId!, idempotencyKey("data-validate"), new AbortController().signal),
    onSuccess: () => {
      void source.refetch();
    },
  });
  const save = useMutation({
    mutationFn: (input: { version: string; body: Record<string, FieldValue> }) =>
      updateSource(
        api,
        resolvedId!,
        {
          name: String(input.body["连接名称"] ?? ""),
          kind: kindValue(String(input.body["类型"] ?? "")),
          license: String(input.body["许可"] ?? ""),
          api_id: String(input.body["接口标识"] ?? ""),
          credential_ref: String(input.body["凭证引用"] ?? ""),
          owner_name: String(input.body["源负责人"] ?? ""),
          scope: String(input.body["允许范围"] ?? ""),
          frequency: String(input.body["更新频率"] ?? ""),
        },
        idempotencyKey("data-source-save"),
        input.version,
        new AbortController().signal,
      ),
    onSuccess: () => {
      void source.refetch();
    },
  });
  if (sourceId === null && fallback.isLoading)
    return <StateView pending error={null}>{null}</StateView>;
  if (resolvedId === null)
    return (
      <StateView pending={false} error={null} empty>
        {null}
      </StateView>
    );
  if (source.isLoading) return <StateView pending error={null}>{null}</StateView>;
  if (source.error)
    return (
      <StateView pending={false} error={source.error}>
        {null}
      </StateView>
    );
  if (!source.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const view = source.data;
  const fields: FieldEntry[] = [
    { name: "连接名称", value: draft["连接名称"] ?? view.name },
    {
      name: "类型",
      value: [
        kindLabel(view.kind),
        ...KIND_OPTIONS.map((option) => option.label).filter(
          (label) => label !== kindLabel(view.kind),
        ),
      ],
    },
    { name: "许可", value: draft["许可"] ?? view.license },
    { name: "接口标识", value: draft["接口标识"] ?? view.api_id },
    { name: "凭证引用", value: draft["凭证引用"] ?? view.credential_ref },
    { name: "源负责人", value: draft["源负责人"] ?? view.owner_name },
    { name: "允许范围", value: draft["允许范围"] ?? view.scope },
    {
      name: "更新频率",
      value: [
        view.frequency,
        ...FREQUENCY_OPTIONS.map((option) => option.label).filter(
          (label) => label !== view.frequency,
        ),
      ],
    },
  ];
  return (
    <FormScreen
      screen={screen}
      parent={{ id: "N01", label: "数据接入" }}
      sections={screen.sections}
      currentSection="N02"
      actions={
        <ActionButton
          label="保存配置"
          action="save-source"
          onClick={() => {
            if (save.isPending) return;
            save.mutate({ version: view.version, body: draft });
          }}
        />
      }
      fields={fields}
      onFieldChange={(name, value) => setDraft((prev) => ({ ...prev, [name]: value }))}
      onSubmit={() => {
        if (validate.isPending) return;
        validate.mutate();
      }}
      onCancel={() => navigate("/N01")}
      operator={view.owner_name}
      updatedAt={formatTime(view.updated_at)}
      objectTitle={view.name}
    />
  );
}

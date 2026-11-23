import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { FormScreen, type FieldEntry, type ScreenDefinition } from "../../components/screen";
import {
  getDataProcessingPolicy,
  idempotencyKey,
  saveDataProcessingPolicy,
  type DataProcessingPolicyInput,
  type DataProcessingPolicyView,
} from "./api";
import { StateView } from "./support";

const REGION_OPTIONS = ["华南一区", "企业自有区域"];
const EXPORT_OPTIONS = ["授权岗位", "仅管理员"];

const LABELS: { label: string; key: keyof DataProcessingPolicyInput }[] = [
  { label: "当前服务商", key: "provider" },
  { label: "任务保留", key: "task_retention" },
  { label: "审计保留", key: "audit_retention" },
  { label: "个人记忆", key: "personal_memory" },
  { label: "生效版本", key: "effective_version" },
  { label: "冻结保留", key: "frozen_retention" },
  { label: "导出记录", key: "export_record" },
  { label: "区域策略版本", key: "region_policy_version" },
];

function toInput(view: DataProcessingPolicyView): DataProcessingPolicyInput {
  return {
    processing_region: view.processing_region,
    provider: view.provider,
    task_retention: view.task_retention,
    audit_retention: view.audit_retention,
    personal_memory: view.personal_memory,
    export_permission: view.export_permission,
    effective_version: view.effective_version,
    frozen_retention: view.frozen_retention,
    export_record: view.export_record,
    region_policy_version: view.region_policy_version,
  };
}

export function DataProcessingPolicyPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [draft, setDraft] = useState<DataProcessingPolicyInput | null>(null);
  const policy = useQuery({
    queryKey: resourceKey(context, "context-policy"),
    queryFn: ({ signal }) => getDataProcessingPolicy(api, signal),
  });
  const save = useMutation({
    mutationFn: (body: DataProcessingPolicyInput) =>
      saveDataProcessingPolicy(
        api,
        body,
        idempotencyKey("policy"),
        new AbortController().signal,
      ),
    onSuccess: () => navigate("/X01"),
  });
  const current = draft ?? (policy.data ? toInput(policy.data) : null);
  const fields: FieldEntry[] = useMemo(() => {
    if (!current) return [];
    return [
      { name: "处理区域", value: [current.processing_region, ...REGION_OPTIONS.filter((v) => v !== current.processing_region)] },
      ...LABELS.map(({ label, key }) => ({ name: label, value: current[key] })),
      { name: "允许导出", value: [current.export_permission, ...EXPORT_OPTIONS.filter((v) => v !== current.export_permission)] },
    ];
  }, [current]);
  const screen: ScreenDefinition = {
    screen_id: "X02",
    title: "数据处理与保留策略",
    module: "系统设置",
    layout: "form",
    fields,
    sections: [],
    primary_action: "保存策略",
    role: "授权管理员",
  };
  return (
    <StateView pending={policy.isPending} error={policy.error}>
      {current ? (
        <FormScreen
          screen={screen}
          fields={fields}
          onFieldChange={(name, value) => {
            if (name === "处理区域")
              setDraft({ ...current, processing_region: String(value) });
            else if (name === "允许导出")
              setDraft({ ...current, export_permission: String(value) });
            else {
              const key = LABELS.find((item) => item.label === name)?.key;
              if (key) setDraft({ ...current, [key]: String(value) });
            }
          }}
          onSubmit={() => save.mutate(current)}
          onCancel={() => navigate("/X01")}
          operator="李晓晴"
          updatedAt="今天 10:28"
        />
      ) : null}
    </StateView>
  );
}

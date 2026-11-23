import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { FieldValue } from "../../components/screen";
import { FormScreen, type ScreenDefinition } from "../../components/screen";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  createMetric,
  getMetric,
  idempotencyKey,
  updateMetric,
  type MetricView,
} from "./api";
import { StateView } from "./support";

const screen: ScreenDefinition = {
  screen_id: "N08",
  title: "指标定义",
  module: "数据接入",
  layout: "form",
  fields: [],
  sections: [
    { id: "N07", label: "指标与对象", href: "#N07" },
    { id: "N08", label: "指标口径", href: "#N08" },
    { id: "N13", label: "关系", href: "#N13" },
    { id: "N14", label: "依赖影响", href: "#N14" },
  ],
  primary_action: "保存定义",
  role: "指标负责人",
};

const FORM_FIELDS = [
  "指标名称",
  "标识",
  "公式",
  "维度",
  "单位",
  "时间边界",
  "时区",
  "负责人",
  "来源",
  "版本",
  "计算口径",
] as const;

function fieldsFrom(view: MetricView): { name: string; value: string }[] {
  return [
    { name: "指标名称", value: view.name },
    { name: "标识", value: view.identifier },
    { name: "公式", value: view.formula },
    { name: "维度", value: view.dimensions },
    { name: "单位", value: view.unit },
    { name: "时间边界", value: view.time_boundary },
    { name: "时区", value: view.timezone },
    { name: "负责人", value: view.owner_name },
    { name: "来源", value: view.source_ref },
    { name: "版本", value: view.source_version },
    { name: "计算口径", value: view.calculation_scope },
  ];
}

const EMPTY_FIELDS = () =>
  FORM_FIELDS.map((name) => ({ name, value: "" }));

export function MetricDefinitionPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const metricId = params.get("definition");
  const [fields, setFields] = useState<{ name: string; value: string }[]>(EMPTY_FIELDS);
  const query = useQuery({
    queryKey: resourceKey(context, "semantics-metric", { metricId }),
    queryFn: async ({ signal }) => {
      const view = await getMetric(api, metricId!, signal);
      setFields(fieldsFrom(view));
      return view;
    },
    enabled: metricId !== null,
  });
  const save = useMutation({
    mutationFn: () => {
      const record = Object.fromEntries(fields.map((field) => [field.name, field.value]));
      const body = {
        name: record["指标名称"] ?? "",
        identifier: record["标识"] ?? "",
        formula: record["公式"] ?? "",
        dimensions: record["维度"] ?? "",
        unit: record["单位"] ?? "",
        currency: "CNY",
        time_boundary: record["时间边界"] ?? "",
        timezone: record["时区"] ?? "",
        owner_id: query.data?.owner_id ?? context.principal_id,
        owner_name: record["负责人"] ?? "",
        source_ref: record["来源"] ?? "",
        source_version: record["版本"] ?? "",
        calculation_scope: record["计算口径"] ?? "",
      };
      if (metricId === null) {
        return createMetric(api, body, idempotencyKey("metric"), new AbortController().signal);
      }
      return updateMetric(
        api,
        metricId,
        body,
        query.data?.version ?? "1",
        idempotencyKey("metric"),
        new AbortController().signal,
      );
    },
    onSuccess: (view) => {
      const search = new URLSearchParams({ definition: view.metric_id });
      navigate(`/N08?${search.toString()}`);
    },
  });
  if (metricId !== null) {
    if (query.isPending) return <StateView pending error={null}>{null}</StateView>;
    if (query.error)
      return (
        <StateView pending={false} error={query.error}>
          {null}
        </StateView>
      );
  }
  const valueOf = (name: string) => fields.find((field) => field.name === name)?.value ?? "";
  return (
    <FormScreen
      screen={screen}
      parent={{ id: "N07", label: "指标与对象目录", href: "#N07" }}
      sections={screen.sections}
      currentSection="N08"
      fields={fields}
      onFieldChange={(name: string, value: FieldValue) =>
        setFields((previous) =>
          previous.map((field) =>
            field.name === name ? { ...field, value: String(value) } : field,
          ),
        )
      }
      onSubmit={() => save.mutate()}
      onCancel={() => navigate("/N07")}
      operator={valueOf("负责人") || "李晓晴"}
      updatedAt="今天 10:28"
      objectTitle={valueOf("指标名称") || "指标定义"}
      related={[
        { id: "N10", label: "业务规则" },
        { id: "N11", label: "兼容检查" },
      ]}
    />
  );
}

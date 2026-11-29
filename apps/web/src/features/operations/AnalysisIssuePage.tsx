import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  FormScreen,
  type FieldEntry,
  type FieldValue,
  type ScreenDefinition,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { createIssue, getMetric, type AnalysisIssueInput } from "./api";
import { formatTime, splitMaterials, StateView } from "./support";

const screen: ScreenDefinition = {
  screen_id: "E03",
  title: "经营问题处理",
  module: "经营分析",
  layout: "form",
  fields: [],
  sections: [
    { id: "E02", label: "指标详情", href: "#E02" },
    { id: "E03", label: "经营问题处理", href: "#E03" },
  ],
  primary_action: "创建事项",
  role: "经营人员",
};

function nextDate(): string {
  const value = new Date();
  value.setUTCDate(value.getUTCDate() + 1);
  return value.toISOString().slice(0, 10);
}

export function AnalysisIssuePage({ context, api, params }: ScreenProps) {
  const queryId = params.get("query");
  const metricCode = params.get("metric") ?? "net_sales";
  const detail = useQuery({
    queryKey: resourceKey(context, "metric-detail", { metricCode, queryId }),
    queryFn: ({ signal }) =>
      getMetric(api, metricCode, queryId ?? undefined, signal),
    enabled: queryId !== null,
  });
  const session = useQuery({
    queryKey: ["session"],
    queryFn: ({ signal }) => api.session(signal),
  });
  if (queryId === null)
    return (
      <StateView pending={false} error={new Error("缺少指标查询记录")}>
        {null}
      </StateView>
    );
  if (detail.isLoading || session.isPending)
    return <StateView pending error={null}>{null}</StateView>;
  if (detail.error)
    return (
      <StateView pending={false} error={detail.error}>
        {null}
      </StateView>
    );
  if (session.error)
    return (
      <StateView pending={false} error={session.error}>
        {null}
      </StateView>
    );
  if (!detail.data || !session.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  return (
    <IssueForm
      api={api}
      queryId={queryId}
      metricCode={detail.data.metric_code}
      metricVersion={detail.data.metric_version}
      metricName={detail.data.name}
      dataAsOf={formatTime(detail.data.data_as_of)}
      ownerId={context.principal_id}
      ownerName={session.data.principal.display_name}
    />
  );
}

function IssueForm({
  api,
  queryId,
  metricCode,
  metricVersion,
  metricName,
  dataAsOf,
  ownerId,
  ownerName,
}: {
  api: ScreenProps["api"];
  queryId: string;
  metricCode: string;
  metricVersion: string;
  metricName: string;
  dataAsOf: string;
  ownerId: string;
  ownerName: string;
}) {
  const navigate = useNavigate();
  const key = useRef(`analysis-issue-${crypto.randomUUID()}`);
  const [fields, setFields] = useState<FieldEntry[]>([
    { name: "事项名称", value: "天河区域销售波动核查" },
    { name: "分析证据", value: `REPORT-${queryId.slice(0, 8)}` },
    {
      name: "待验证原因",
      value: "同口径昨日相比净销售额下降；跨日退款与缺货分别核查",
    },
    { name: "责任人", value: ownerName },
    { name: "处理期限", value: nextDate() },
    { name: "关联指标", value: `${metricCode} ${metricVersion}` },
    { name: "优先级", value: ["高", "中", "低"] },
    { name: "处理范围", value: `广东运营中心 / 2026-11-01 至 2026-11-07` },
    { name: "验证材料", value: "销售结算、退款完成时点、库存缺货快照" },
  ]);
  const mutation = useMutation({
    mutationFn: (input: AnalysisIssueInput) =>
      createIssue(api, input, key.current, new AbortController().signal),
    onSuccess: () => navigate("/E01"),
  });
  const value = (name: string): FieldValue =>
    fields.find((field) => field.name === name)?.value ?? "";
  const change = (name: string, next: FieldValue) =>
    setFields((current) =>
      current.map((field) =>
        field.name === name ? { ...field, value: next } : field,
      ),
    );
  const submit = () => {
    if (mutation.isPending) return;
    const materials = splitMaterials(value("验证材料"));
    const rawPriority = value("优先级");
    const priority = (
      Array.isArray(rawPriority) ? String(rawPriority[0]) : String(rawPriority)
    ) as "高" | "中" | "低";
    const input: AnalysisIssueInput = {
      query_id: queryId,
      name: String(value("事项名称")).trim(),
      evidence_ref: String(value("分析证据")).trim(),
      hypothesis: String(value("待验证原因")).trim(),
      owner_id: ownerId,
      owner_name: ownerName,
      due_date: String(value("处理期限")),
      metric_code: metricCode,
      metric_version: metricVersion,
      priority,
      scope: String(value("处理范围")).trim(),
      verification_materials: materials,
    };
    mutation.mutate(input);
  };
  const screenWithFields: ScreenDefinition = {
    ...screen,
    fields,
    role: "经营人员",
  };
  return (
    <>
      <FormScreen
        screen={screenWithFields}
        parent={{ id: "E01", label: "经营分析" }}
        sections={screen.sections}
        currentSection="E03"
        fields={fields}
        onFieldChange={change}
        onSubmit={submit}
        onCancel={() => navigate("/E01")}
        operator={ownerName}
        updatedAt={dataAsOf}
        objectTitle={`${metricName} · ${metricCode}`}
        related={[
          { id: "E01", label: "返回经营分析", href: "#E01" },
          { id: "E02", label: "查看指标详情", href: "#E02" },
        ]}
      />
      {mutation.error ? <ErrorPanel error={mutation.error} /> : null}
      {mutation.isPending ? (
        <p className="caption" role="status">
          正在创建事项
        </p>
      ) : null}
    </>
  );
}

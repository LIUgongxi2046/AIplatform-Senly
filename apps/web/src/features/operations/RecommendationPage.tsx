import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ReviewScreen,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import {
  getInventory,
  getRecommendation,
  patchRecommendation,
  type Recommendation,
} from "./api";
import { formatTime, StateView } from "./support";

const sections = [
  { id: "I03", label: "1 异常", href: "#I03" },
  { id: "I04", label: "2 建议", href: "#I04" },
  { id: "I05", label: "3 申请", href: "#I05" },
  { id: "I06", label: "4 审批", href: "#I06" },
];

export function RecommendationPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const recommendationId = params.get("recommendation");
  const caseId = params.get("case");
  const recommendation = useQuery({
    queryKey: resourceKey(context, "inventory-recommendation", {
      recommendationId,
    }),
    queryFn: ({ signal }) =>
      getRecommendation(api, recommendationId!, signal),
    enabled: recommendationId !== null,
  });
  const exception = useQuery({
    queryKey: resourceKey(context, "inventory-case", { caseId }),
    queryFn: ({ signal }) => getInventory(api, caseId!, signal),
    enabled: caseId !== null,
  });
  const [notice, setNotice] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: ({
      value,
      quantity,
      reason,
      intent,
    }: {
      value: Recommendation;
      quantity: string;
      reason: string;
      intent: "save" | "confirm";
    }) =>
      patchRecommendation(
        api,
        value.recommendation_id,
        { quantity, reason, intent },
        value.version,
        `recommendation-patch-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
    onSuccess: (value) => {
      if (value.status === "Confirmed")
        navigate(
          `/I05?recommendation=${encodeURIComponent(value.recommendation_id)}&case=${encodeURIComponent(value.case_id)}`,
        );
      else setNotice(value.status_label);
    },
  });
  if (recommendationId === null)
    return (
      <StateView pending={false} error={new Error("缺少处置建议编号")}>
        {null}
      </StateView>
    );
  if (recommendation.isLoading || exception.isLoading)
    return <StateView pending error={null}>{null}</StateView>;
  if (recommendation.error || exception.error)
    return (
      <StateView
        pending={false}
        error={recommendation.error ?? exception.error}
      >
        {null}
      </StateView>
    );
  if (!recommendation.data || !exception.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const value = recommendation.data;
  const item = exception.data;
  const fields: FieldEntry[] = [
    { name: "商品", value: item.product_name },
    { name: "当前库存", value: `${value.current_stock} ${value.unit}` },
    { name: "建议数量", value: Number(value.quantity) },
    { name: "单位", value: value.unit },
    { name: "依据", value: value.basis },
    { name: "建议版本", value: `REC-v${value.revision}` },
    { name: "有效时间", value: formatTime(value.valid_until) },
    { name: "人工修改理由", value: value.modification_reason },
    { name: "建议状态", value: value.status_label },
    { name: "确认人", value: value.confirmed_name ?? "尚未确认" },
  ];
  const screen: ScreenDefinition = {
    screen_id: "I04",
    title: `${item.product_name} ${value.unit}`,
    module: "库存供应链",
    layout: "review",
    fields,
    sections,
    primary_action: "确认建议",
    role: "供应链人员",
  };
  const readOnly = value.status !== "Pending";
  const submit = (form: HTMLFormElement) => {
    if (mutation.isPending) return;
    const data = new FormData(form);
    const quantity = String(data.get("建议数量") ?? "").trim();
    if (Number(quantity) <= 0) {
      setNotice("建议数量必须大于零");
      return;
    }
    const decision = String(data.get("决定") ?? "");
    mutation.mutate({
      value,
      quantity,
      reason: String(data.get("依据") ?? "").trim(),
      intent: decision === "确认当前记录" ? "confirm" : "save",
    });
  };
  return (
    <>
      <ReviewScreen
        screen={screen}
        parent={{ id: "I03", label: "异常详情", href: `#I03?case=${encodeURIComponent(item.case_id)}` }}
        sections={sections}
        currentSection="I04"
        fields={fields}
        readOnly={readOnly}
        primaryHref={
          value.can_apply
            ? `#I05?recommendation=${encodeURIComponent(value.recommendation_id)}&case=${encodeURIComponent(value.case_id)}`
            : `#I03?case=${encodeURIComponent(value.case_id)}`
        }
        documentSource={`${value.snapshot_version} · ${formatTime(value.source_as_of)}`}
        documentTag={`RULE ${value.rule_version}`}
        documentTitle={`${item.product_name} · ${item.store_name}`}
        onSubmit={submit}
        related={[
          {
            id: "I03",
            label: "查看异常详情",
            href: `#I03?case=${encodeURIComponent(value.case_id)}`,
          },
          {
            id: "I05",
            label: "提交审批申请",
            href: `#I05?recommendation=${encodeURIComponent(value.recommendation_id)}&case=${encodeURIComponent(value.case_id)}`,
          },
        ]}
      />
      {notice ? (
        <p className="caption" role="status">
          {notice}
        </p>
      ) : null}
      {mutation.error ? <ErrorPanel error={mutation.error} /> : null}
      {mutation.isPending ? (
        <p className="caption" role="status">
          正在保存建议版本
        </p>
      ) : null}
    </>
  );
}

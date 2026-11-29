import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ActionLink,
  Facts,
  FormScreen,
  Panel,
  type FieldEntry,
  type FieldValue,
  type ScreenDefinition,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import {
  createApproval,
  getInventory,
  getRecommendation,
  listApprovers,
  type ApprovalCreateInput,
} from "./api";
import { formatMoney, formatTime, StateView } from "./support";

const sections = [
  { id: "I03", label: "1 异常", href: "#I03" },
  { id: "I04", label: "2 建议", href: "#I04" },
  { id: "I05", label: "3 申请", href: "#I05" },
  { id: "I06", label: "4 审批", href: "#I06" },
];

export function ApprovalFormPage({ context, api, params }: ScreenProps) {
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
  const approvers = useQuery({
    queryKey: resourceKey(context, "inventory-approvers", { caseId }),
    queryFn: ({ signal }) => listApprovers(api, caseId!, signal),
    enabled: caseId !== null,
  });
  if (recommendationId === null || caseId === null)
    return (
      <StateView
        pending={false}
        error={new Error("缺少处置建议或库存异常编号")}
      >
        {null}
      </StateView>
    );
  if (recommendation.isLoading || exception.isLoading || approvers.isLoading)
    return <StateView pending error={null}>{null}</StateView>;
  if (recommendation.error || exception.error || approvers.error)
    return (
      <StateView
        pending={false}
        error={
          recommendation.error ?? exception.error ?? approvers.error ?? null
        }
      >
        {null}
      </StateView>
    );
  if (!recommendation.data || !exception.data || !approvers.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const value = recommendation.data;
  const item = exception.data;
  if (value.status !== "Confirmed" || !value.can_apply)
    return (
      <StateView pending={false} error={null} empty>
        <p role="status">处置建议尚未确认，不能提交审批。</p>
        <ActionLink
          href={`#I04?recommendation=${encodeURIComponent(value.recommendation_id)}&case=${encodeURIComponent(value.case_id)}`}
          label="返回确认处置建议"
        />
      </StateView>
    );
  return (
    <ApprovalForm
      api={api}
      recommendationId={value.recommendation_id}
      recommendationVersion={value.version}
      quantity={value.quantity}
      unit={value.unit}
      product={item.product_name}
      store={item.store_name}
      caseId={value.case_id}
      amount={formatMoney(
        String(Number(value.quantity) * Number(item.unit_price)),
      )}
      approvers={approvers.data}
      onCreated={(approvalId, createdCase) =>
        navigate(
          `/I06?approval=${encodeURIComponent(approvalId)}&case=${encodeURIComponent(createdCase)}`,
        )
      }
      onCancel={() =>
        navigate(
          `/I04?recommendation=${encodeURIComponent(value.recommendation_id)}&case=${encodeURIComponent(value.case_id)}`,
        )
      }
    />
  );
}

function ApprovalForm({
  api,
  recommendationId,
  recommendationVersion,
  quantity,
  unit,
  product,
  store,
  caseId,
  amount,
  approvers,
  onCreated,
  onCancel,
}: {
  api: ScreenProps["api"];
  recommendationId: string;
  recommendationVersion: string;
  quantity: string;
  unit: string;
  product: string;
  store: string;
  caseId: string;
  amount: string;
  approvers: { approver_id: string; approver_name: string; position: string }[];
  onCreated: (approvalId: string, caseId: string) => void;
  onCancel: () => void;
}) {
  const originalFlow = "ERP 门店补货审批";
  const [fields, setFields] = useState<FieldEntry[]>(() => [
    { name: "申请名称", value: `${store} ${product} 补货` },
    { name: "审批人", value: approvers.map((item) => item.approver_name) },
    {
      name: "有效期限",
      value: new Date(Date.now() + 86_400_000).toISOString().slice(0, 10),
    },
    { name: "申请理由", value: "补足安全库存，保障门店可用库存" },
  ]);
  const summary: FieldEntry[] = [
    { name: "商品", value: product },
    { name: "数量", value: `${quantity} ${unit}` },
    { name: "建议版本", value: `REC-v${recommendationVersion}` },
    { name: "申请金额", value: amount },
    { name: "原流程", value: originalFlow },
  ];
  const mutation = useMutation({
    mutationFn: (input: ApprovalCreateInput) =>
      createApproval(
        api,
        input,
        `approval-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
    onSuccess: (approval) => onCreated(approval.approval_id, approval.case_id),
  });
  const submit = () => {
    if (mutation.isPending) return;
    const approverName =
      fields.find((field) => field.name === "审批人")?.value ?? "";
    const name = Array.isArray(approverName)
      ? (approverName[0] ?? "")
      : String(approverName);
    const approver = approvers.find((item) => item.approver_name === name);
    if (!approver) throw new Error("请选择当前有效的审批岗位");
    const title = String(
      fields.find((field) => field.name === "申请名称")?.value ?? "",
    ).trim();
    if (!title) throw new Error("申请名称不能为空");
    const valid = String(
      fields.find((field) => field.name === "有效期限")?.value ?? "",
    );
    mutation.mutate({
      recommendation_id: recommendationId,
      recommendation_version: recommendationVersion,
      approver_id: approver.approver_id,
      approver_name: approver.approver_name,
      title,
      valid_until: `${valid}T23:59:59Z`,
      original_flow: originalFlow,
      reason: String(
        fields.find((field) => field.name === "申请理由")?.value ?? "",
      ).trim(),
    });
  };
  const change = (name: string, next: FieldValue) => {
    setFields((current) =>
      current.map((field) =>
        field.name === name ? { ...field, value: next } : field,
      ),
    );
  };
  const screen: ScreenDefinition = {
    screen_id: "I05",
    title: "审批申请",
    module: "库存供应链",
    layout: "form",
    fields,
    sections,
    primary_action: "提交当前版本复核",
    role: "申请人",
  };
  return (
    <>
      <Panel title="审批参数">
        <Facts fields={summary} />
      </Panel>
      <FormScreen
        screen={screen}
        parent={{ id: "I04", label: "处置建议" }}
        sections={sections}
        currentSection="I05"
        fields={fields}
        onFieldChange={change}
        onSubmit={submit}
        onCancel={onCancel}
        operator="李晓晴"
        updatedAt={formatTime(new Date().toISOString())}
        objectTitle={`${product} ${unit}`}
        related={[
          {
            id: "I04",
            label: "返回处置建议",
            href: `#I04?recommendation=${encodeURIComponent(recommendationId)}&case=${encodeURIComponent(caseId)}`,
          },
          {
            id: "I06",
            label: "查看审批详情",
            href: "#I06",
          },
        ]}
      />
      {mutation.error ? <ErrorPanel error={mutation.error} /> : null}
      {mutation.isPending ? (
        <p className="caption" role="status">
          正在提交原审批
        </p>
      ) : null}
    </>
  );
}

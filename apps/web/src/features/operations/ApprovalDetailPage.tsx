import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ActionLink,
  DetailScreen,
  PrimaryAction,
  type FieldEntry,
  type PhaseState,
  type ScreenDefinition,
} from "../../components/screen";
import { getApproval, type Approval } from "./api";
import { formatMoney, formatTime, StateView } from "./support";

const sections = [
  { id: "I03", label: "1 异常", href: "#I03" },
  { id: "I04", label: "2 建议", href: "#I04" },
  { id: "I05", label: "3 申请", href: "#I05" },
  { id: "I06", label: "4 审批", href: "#I06" },
  { id: "L11", label: "审批时效核查", href: "#L11" },
];

function phases(item: Approval): PhaseState[] {
  const approved = item.status === "Approved";
  const rejected = item.status === "Rejected";
  const pending = item.status === "Pending";
  return [
    {
      id: "exception",
      label: "库存异常登记",
      state: "completed",
      description: "库存与批次快照已核对",
      target: `I03?case=${encodeURIComponent(item.case_id)}`,
    },
    {
      id: "recommendation",
      label: "处置建议确认",
      state: "completed",
      description: `建议版本 r${item.recommendation_revision}`,
      target: `I04?recommendation=${encodeURIComponent(item.recommendation_id)}&case=${encodeURIComponent(item.case_id)}`,
    },
    {
      id: "application",
      label: "提交审批申请",
      state: "completed",
      at: formatTime(item.submitted_at).slice(11, 16),
      description: `${item.approval_number} · ${item.external_ref}`,
      target: `I05?recommendation=${encodeURIComponent(item.recommendation_id)}&case=${encodeURIComponent(item.case_id)}`,
    },
    {
      id: "approval",
      label: "原审批岗位决定",
      state: approved ? "completed" : rejected ? "failed" : pending ? "running" : "cancelled",
      ...(item.decided_at
        ? { at: formatTime(item.decided_at).slice(11, 16) }
        : {}),
      description: item.decision_reason ?? "等待原审批岗位返回决定",
      target: `I06?approval=${encodeURIComponent(item.approval_id)}`,
    },
    {
      id: "submit",
      label: "提交原系统",
      state: approved ? "running" : "pending",
      description: approved ? "批准参数有效后进入执行校验" : "尚未取得有效批准",
    },
    {
      id: "receipt",
      label: "接收回执",
      state: "pending",
      description: "按原请求编号查询处理结果",
    },
    {
      id: "fulfillment",
      label: "履约核对",
      state: "pending",
      description: "核对发运、实收与未完成差异",
    },
  ];
}

export function ApprovalDetailPage({ context, api, params }: ScreenProps) {
  const approvalId = params.get("approval");
  const query = useQuery({
    queryKey: resourceKey(context, "inventory-approval", { approvalId }),
    queryFn: ({ signal }) => getApproval(api, approvalId!, signal),
    enabled: approvalId !== null,
  });
  if (approvalId === null)
    return (
      <StateView pending={false} error={new Error("缺少审批编号")}>
        {null}
      </StateView>
    );
  if (query.isLoading) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  if (!query.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const item = query.data;
  const fields: FieldEntry[] = [
    { name: "审批编号", value: item.approval_number },
    ...(item.title ? [{ name: "申请名称", value: item.title }] : []),
    ...(item.case_number ? [{ name: "业务对象", value: item.case_number }] : []),
    ...(item.run_id ? [{ name: "关联审批任务", value: item.run_id }] : []),
    { name: "申请人", value: item.applicant_name },
    { name: "审批人", value: item.approver_name },
    { name: "决定", value: item.decision === null ? "尚未决定" : item.decision === "approve" ? "同意" : "拒绝" },
    { name: "批准数量", value: item.approved_quantity ? `${item.approved_quantity} ${item.unit}` : "尚未批准" },
    { name: "批准金额", value: formatMoney(item.amount) },
    { name: "批准原因", value: item.decision_reason ?? item.reason },
    { name: "原审批依据", value: item.authority_ref ?? "尚未登记" },
    { name: "有效期", value: formatTime(item.valid_until) },
    { name: "资源核验", value: item.resource_check },
    { name: "参数摘要", value: item.parameter_digest },
    { name: "原流程", value: item.original_flow },
    { name: "当前库存", value: `${item.current_stock} ${item.unit}` },
    { name: "安全库存", value: `${item.safety_stock} ${item.unit}` },
    { name: "时效状态", value: item.timeliness_label },
    { name: "审批状态", value: item.status_label },
  ];
  const screen: ScreenDefinition = {
    screen_id: "I06",
    title: `${item.approval_number} · 审批详情`,
    module: "库存供应链",
    layout: "detail",
    fields,
    sections,
    primary_action: "核验执行条件",
    role: "申请及审批人员",
  };
  const timelinessHref = `#L11?approval=${encodeURIComponent(item.approval_id)}&case=${encodeURIComponent(item.case_id)}`;
  const r03Href =
    item.run_id && item.wait_id
      ? `#R03?run=${encodeURIComponent(item.run_id)}&wait=${encodeURIComponent(item.wait_id)}&return=${encodeURIComponent(`#I06?approval=${item.approval_id}&case=${item.case_id}`)}`
      : null;
  const i07Href =
    item.status === "Approved" && item.case_number
      ? `#I07?case=${encodeURIComponent(item.case_number)}${item.run_id ? `&run=${encodeURIComponent(item.run_id)}` : ""}`
      : null;
  return (
    <DetailScreen
      screen={screen}
      parent={{ id: "I05", label: "审批申请", href: `#I05?recommendation=${encodeURIComponent(item.recommendation_id)}&case=${encodeURIComponent(item.case_id)}` }}
      fields={fields}
      sections={sections}
      currentSection="I06"
      actions={
        <>
          <PrimaryAction label={screen.primary_action} href={timelinessHref} />
          {item.status === "Pending" && r03Href ? (
            <ActionLink
              href={r03Href}
              label="前往 R03 人工审批"
              kind="button primary"
            />
          ) : null}
          {i07Href ? (
            <ActionLink
              href={i07Href}
              label="前往 I07 提交业务单据"
              kind="button primary"
            />
          ) : null}
        </>
      }
      activity={[
        {
          avatar: "李",
          name: item.applicant_name,
          description: `提交当前版本复核 · ${formatTime(item.submitted_at)}`,
        },
        {
          avatar: "陈",
          name: item.approver_name,
          description: item.decided_at
            ? `${item.status_label} · ${formatTime(item.decided_at)}`
            : "审批岗位尚未返回决定",
        },
      ]}
      related={[
        {
          id: "I05",
          label: "审批申请",
          href: `#I05?recommendation=${encodeURIComponent(item.recommendation_id)}&case=${encodeURIComponent(item.case_id)}`,
        },
        {
          id: "L11",
          label: "审批时效核查",
          href: timelinessHref,
        },
        ...(r03Href
          ? [{ id: "R03", label: "R03 人工审批", href: r03Href }]
          : []),
        ...(i07Href
          ? [{ id: "I07", label: "提交业务单据", href: i07Href }]
          : []),
      ]}
      timeline={phases(item)}
    />
  );
}

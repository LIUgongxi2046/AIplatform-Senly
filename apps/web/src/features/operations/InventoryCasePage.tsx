import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  DetailScreen,
  PrimaryAction,
  type FieldEntry,
  type PhaseState,
  type ScreenDefinition,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import {
  createRecommendation,
  getInventory,
  type InventoryException,
} from "./api";
import { formatTime, StateView } from "./support";

const sections = [
  { id: "I01", label: "库存供应链", href: "#I01" },
  { id: "I02", label: "库存异常", href: "#I02" },
  { id: "I03", label: "1 异常", href: "#I03" },
  { id: "I04", label: "2 建议", href: "#I04" },
  { id: "I05", label: "3 申请", href: "#I05" },
  { id: "I06", label: "4 审批", href: "#I06" },
];

function phases(item: InventoryException): PhaseState[] {
  const inFulfillment = [
    "SourceAccepted",
    "PartiallyFulfilled",
    "Completed",
  ].includes(item.status);
  const completed = item.status === "Completed";
  const afterApproval = item.status === "Approved" || inFulfillment;
  const pendingApproval = item.status === "PendingApproval";
  const returned = ["Returned", "Deferred"].includes(item.status);
  return [
    {
      id: "exception",
      label: "登记库存异常",
      state: "completed",
      at: formatTime(item.data_as_of).slice(11, 16),
      description: `${item.source} 返回 ${item.source_version}`,
      target: `I03?case=${encodeURIComponent(item.case_id)}`,
    },
    {
      id: "recommendation",
      label: "计算处置建议",
      state: item.latest_recommendation_id ? "completed" : "running",
      description: item.latest_recommendation_id
        ? `建议版本 ${item.latest_recommendation_id.slice(0, 8)}`
        : "等待按当前库存快照计算",
      ...(item.latest_recommendation_id ? { target: `I04?recommendation=${encodeURIComponent(item.latest_recommendation_id)}&case=${encodeURIComponent(item.case_id)}` } : {}),
    },
    {
      id: "application",
      label: "提交审批申请",
      state: pendingApproval || afterApproval ? "completed" : "pending",
      description: "提交已确认的建议版本与原审批流程",
      ...(item.latest_recommendation_id ? { target: `I05?recommendation=${encodeURIComponent(item.latest_recommendation_id)}&case=${encodeURIComponent(item.case_id)}` } : {}),
    },
    {
      id: "approval",
      label: "原审批决定",
      state: afterApproval ? "completed" : pendingApproval ? "running" : returned ? "failed" : "pending",
      description: afterApproval
        ? "原审批已批准当前参数版本"
        : pendingApproval
          ? "等待审批岗位返回决定"
          : returned
            ? "需要重新核对建议参数"
            : "尚未提交审批",
    },
    {
      id: "submit",
      label: "提交原系统",
      state: inFulfillment ? "completed" : item.status === "Approved" ? "running" : "pending",
      description: inFulfillment
        ? "已携带唯一业务键出站建单"
        : "获得有效批准后进入执行校验",
      ...(afterApproval ? {target: `I07?case=${encodeURIComponent(item.case_number)}`} : {}),
    },
    {
      id: "receipt",
      label: "接收回执",
      state: inFulfillment ? "completed" : "pending",
      description: inFulfillment
        ? "原系统已返回单据与出库回执"
        : "按原请求编号查询处理结果",
      ...(inFulfillment ? {target: `I08?case=${encodeURIComponent(item.case_number)}`} : {}),
    },
    {
      id: "fulfillment",
      label: "履约核对",
      state: completed ? "completed" : inFulfillment ? "running" : "pending",
      description: completed
        ? "履约签收已完成并归档"
        : "核对发运、实收与未完成差异",
      target: "I10",
    },
  ];
}

export function InventoryCasePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const caseId = params.get("case");
  const query = useQuery({
    queryKey: resourceKey(context, "inventory-case", { caseId }),
    queryFn: ({ signal }) => getInventory(api, caseId!, signal),
    enabled: caseId !== null,
  });
  const recommendation = useMutation({
    mutationFn: (item: InventoryException) =>
      createRecommendation(
        api,
        item.case_id,
        { reason: "按当前库存快照计算" },
        `recommendation-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
    onSuccess: (value) => {
      navigate(
        `/I04?recommendation=${encodeURIComponent(value.recommendation_id)}&case=${encodeURIComponent(value.case_id)}`,
      );
    },
  });
  if (caseId === null)
    return (
      <StateView pending={false} error={new Error("缺少库存异常编号")}>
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
    { name: "商品", value: item.product_name },
    { name: "商品编号", value: item.sku },
    { name: "门店", value: item.store_name },
    { name: "批次", value: item.batch },
    { name: "异常类型", value: item.exception_type },
    { name: "可用库存", value: `${item.current_stock} ${item.unit}` },
    { name: "安全库存", value: `${item.safety_stock} ${item.unit}` },
    {
      name: "建议补货",
      value: item.latest_recommendation_id
        ? "已生成处置建议，打开后核对数量与依据"
        : "尚未计算",
    },
    { name: "数据来源", value: item.source },
    { name: "数据时点", value: formatTime(item.data_as_of) },
    { name: "源版本", value: item.source_version },
    { name: "规则版本", value: item.rule_version },
    { name: "状态", value: item.status_label },
    { name: "责任人", value: item.owner_name },
    { name: "关联任务", value: item.case_number },
  ];
  const screen: ScreenDefinition = {
    screen_id: "I03",
    title: `${item.product_name} ${item.unit}`,
    module: "库存供应链",
    layout: "detail",
    fields,
    sections,
    primary_action: item.latest_recommendation_id ? "查看处置建议" : "计算建议",
    role: "供应链人员",
  };
  const openRecommendation = () => {
    if (recommendation.isPending) return;
    if (item.latest_recommendation_id)
      navigate(
        `/I04?recommendation=${encodeURIComponent(item.latest_recommendation_id)}&case=${encodeURIComponent(item.case_id)}`,
      );
    else recommendation.mutate(item);
  };
  return (
    <>
      <DetailScreen
        screen={screen}
        parent={{ id: "I02", label: "库存异常" }}
        fields={fields}
        sections={sections}
        currentSection="I03"
        actions={
          <>
            {item.can_recommend && item.latest_recommendation_id ? (
              <button
                type="button"
                className="button"
                disabled={recommendation.isPending}
                onClick={() => recommendation.mutate(item)}
              >
                重新生成建议
              </button>
            ) : null}
            <PrimaryAction
              label={screen.primary_action}
              onClick={openRecommendation}
            />
          </>
        }
        activity={[
          {
            avatar: "系",
            name: "系统同步",
            description: `${item.source} 已登记库存异常 · ${formatTime(item.data_as_of)}`,
          },
          {
            avatar: "陈",
            name: item.owner_name,
            description: `当前处理 ${item.status_label} · 下一步 ${item.next_step}`,
          },
        ]}
        related={[
          { id: "I02", label: "返回库存异常", href: "#I02" },
          {
            id: "I04",
            label: "处置建议",
            href: item.latest_recommendation_id
              ? `#I04?recommendation=${encodeURIComponent(item.latest_recommendation_id)}&case=${encodeURIComponent(item.case_id)}`
              : "#I04",
          },
          { id: "N10", label: "查看库存规则", href: "#N10" },
        ]}
        timeline={phases(item)}
      />
      {recommendation.error ? (
        <ErrorPanel error={recommendation.error} />
      ) : null}
      {recommendation.isPending ? (
        <p className="caption" role="status">
          正在按当前库存快照计算建议
        </p>
      ) : null}
    </>
  );
}

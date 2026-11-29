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
  confirmReply,
  getReply,
  getTicket,
  type ReplyConfirmInput,
} from "./api";
import { StateView } from "./support";

const DECISION_MAP: Record<string, "approved" | "returned" | "deferred"> = {
  确认当前记录: "approved",
  退回补充材料: "returned",
  暂缓处理: "deferred",
};

export function ReplyConfirmPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const ticketId = params.get("ticket");
  const replyId = params.get("reply");
  const ticket = useQuery({
    queryKey: resourceKey(context, "support-ticket-confirm", { ticketId }),
    queryFn: ({ signal }) => getTicket(api, ticketId!, signal),
    enabled: ticketId !== null,
  });
  const reply = useQuery({
    queryKey: resourceKey(context, "support-reply", { replyId }),
    queryFn: ({ signal }) => getReply(api, replyId!, signal),
    enabled: replyId !== null,
  });
  const mutation = useMutation({
    mutationFn: (input: ReplyConfirmInput) =>
      confirmReply(
        api,
        replyId!,
        input,
        `confirm-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
    onSuccess: () =>
      navigate(
        `/C05?ticket=${encodeURIComponent(ticketId ?? "")}&reply=${encodeURIComponent(replyId ?? "")}`,
      ),
  });
  if (ticketId === null || replyId === null)
    return (
      <StateView pending={false} error={new Error("缺少工单或回复编号")}>
        {null}
      </StateView>
    );
  if (ticket.isLoading || reply.isLoading)
    return <StateView pending error={null}>{null}</StateView>;
  if (ticket.error || reply.error)
    return (
      <StateView pending={false} error={ticket.error ?? reply.error ?? null}>
        {null}
      </StateView>
    );
  if (!ticket.data || !reply.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const ticketData = ticket.data;
  const replyData = reply.data;
  if (replyData.ticket_id !== ticketData.ticket_id)
    return (
      <StateView
        pending={false}
        error={new Error("工单与回复归属不一致，请返回原工单重新进入确认页")}
      >
        {null}
      </StateView>
    );
  const fields: FieldEntry[] = [
    { name: "接收对象", value: `会员 ${ticketData.member_name}` },
    { name: "原渠道", value: ticketData.channel },
    { name: "工单", value: ticketData.ticket_number },
    { name: "内容版本", value: replyData.reply_number },
    {
      name: "事实检查",
      value:
        ticketData.order_facts.length > 0
          ? "订单事实与记录一致"
          : "无订单事实",
    },
    { name: "权限检查", value: "当前客服岗位可回复" },
  ];
  const screen: ScreenDefinition = {
    screen_id: "C04",
    title: "答复发送确认",
    module: "客户服务",
    layout: "review",
    fields,
    sections: [
      { id: "C03", label: "答复编辑", href: "#C03" },
      { id: "C04", label: "答复发送确认", href: "#C04" },
      { id: "C05", label: "发送与工单结果", href: "#C05" },
    ],
    primary_action: "保存复核并进入回执页",
    role: "客服人员",
  };
  const submit = (form: HTMLFormElement) => {
    if (mutation.isPending) return;
    const data = new FormData(form);
    const decisionLabel = String(data.get("决定") ?? "");
    const decision = DECISION_MAP[decisionLabel];
    if (!decision) throw new Error("复核决定无效");
    const reason = String(data.get("依据") ?? "").trim();
    if (!reason) throw new Error("复核依据不能为空");
    const verified = data.get("verified") === "on";
    mutation.mutate({
      ticket_id: ticketData.ticket_id,
      decision,
      reason,
      verified,
    });
  };
  return (
    <>
      <ReviewScreen
        screen={screen}
        parent={{ id: "C03", label: "答复编辑", href: `#C03?ticket=${encodeURIComponent(ticketId)}` }}
        sections={screen.sections}
        currentSection="C04"
        fields={fields}
        documentSource={`本次回复快照 · ${replyData.reply_number}`}
        documentTag="回复快照"
        documentTitle={replyData.content.slice(0, 80)}
        onSubmit={submit}
      />
      {mutation.error ? <ErrorPanel error={mutation.error} /> : null}
      {mutation.isPending ? (
        <p className="caption" role="status">
          正在保存复核决定
        </p>
      ) : null}
    </>
  );
}

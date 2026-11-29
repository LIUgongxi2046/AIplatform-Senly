import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  DetailScreen,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import { getTicket, replyResult } from "./api";
import { StateView, formatTime } from "./support";

export function SendResultPage({ context, api, params }: ScreenProps) {
  const ticketId = params.get("ticket");
  const replyId = params.get("reply");
  const ticket = useQuery({
    queryKey: resourceKey(context, "support-ticket-result", { ticketId }),
    queryFn: ({ signal }) => getTicket(api, ticketId!, signal),
    enabled: ticketId !== null,
  });
  const reply = useQuery({
    queryKey: resourceKey(context, "support-reply-result", { replyId }),
    queryFn: ({ signal }) => replyResult(api, replyId!, signal),
    enabled: replyId !== null,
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
        error={new Error("工单与回复归属不一致，请返回原工单查看回执")}
      >
        {null}
      </StateView>
    );
  const fields: FieldEntry[] = [
    { name: "发送请求", value: replyData.channel_request_id ?? "未发送" },
    { name: "渠道回执", value: replyData.receipt_label ?? "尚未取得" },
    { name: "原工单状态", value: ticketData.status_label },
    { name: "发送时间", value: formatTime(replyData.sent_at) },
    { name: "回复版本", value: replyData.reply_number },
  ];
  const screen: ScreenDefinition = {
    screen_id: "C05",
    title: "渠道回执与服务结果",
    module: "客户服务",
    layout: "detail",
    fields,
    sections: [
      { id: "C04", label: "答复发送确认", href: "#C04" },
      { id: "C05", label: "发送与工单结果", href: "#C05" },
    ],
    primary_action: "查询原结果",
    role: "客服人员",
  };
  return (
    <DetailScreen
      screen={screen}
      parent={{ id: "C04", label: "答复发送确认", href: `#C04?ticket=${encodeURIComponent(ticketId)}&reply=${encodeURIComponent(replyId)}` }}
      sections={screen.sections}
      currentSection="C05"
      fields={fields}
      document={{
        tag: "原发送请求",
        title: replyData.reply_number,
        body: (
          <div>
            <p>{replyData.content}</p>
            <p className="caption">复核决定：{replyData.decision_label ?? "未复核"}</p>
          </div>
        ),
      }}
      timeline={ticketData.events.map((event) => ({
        id: event.event_id,
        label: event.title,
        state:
          event.kind === "reply.sent"
            ? "completed"
            : event.kind === "reply.returned" || event.kind === "reply.deferred"
              ? "cancelled"
              : "completed",
        at: formatTime(event.occurred_at),
        description: event.detail,
      }))}
      related={[
        {
          id: "C02",
          label: "返回客服工单",
          href: `#C02?ticket=${encodeURIComponent(ticketId)}`,
        },
      ]}
    />
  );
}

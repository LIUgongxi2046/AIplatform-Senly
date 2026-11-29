import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  DetailScreen,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import { getTicket } from "./api";
import { StateView, formatTime } from "./support";

export function TicketDetailPage({ context, api, params }: ScreenProps) {
  const ticketId = params.get("ticket");
  const ticket = useQuery({
    queryKey: resourceKey(context, "support-ticket", { ticketId }),
    queryFn: ({ signal }) => getTicket(api, ticketId!, signal),
    enabled: ticketId !== null,
  });
  if (ticketId === null)
    return (
      <StateView pending={false} error={new Error("缺少工单编号")}>
        {null}
      </StateView>
    );
  if (ticket.isLoading)
    return <StateView pending error={null}>{null}</StateView>;
  if (ticket.error)
    return (
      <StateView pending={false} error={ticket.error}>
        {null}
      </StateView>
    );
  if (!ticket.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const data = ticket.data;
  const fields: FieldEntry[] = [
    { name: "工单编号", value: data.ticket_number },
    { name: "会员", value: data.member_name },
    { name: "责任人", value: data.assignee_name },
    { name: "订单编号", value: data.order_number ?? "未关联" },
    { name: "原渠道", value: data.channel },
    { name: "状态", value: data.status_label },
    {
      name: "订单事实版本",
      value: data.order_facts_version ?? "未取得",
    },
    {
      name: "事实时点",
      value: formatTime(data.order_facts_as_of),
    },
  ];
  const screen: ScreenDefinition = {
    screen_id: "C02",
    title: data.subject,
    module: "客户服务",
    layout: "detail",
    fields,
    sections: [
      { id: "C01", label: "服务工单", href: "#C01" },
      { id: "C02", label: "客服工单", href: "#C02" },
      { id: "C03", label: "答复编辑", href: "#C03" },
    ],
    primary_action: "编辑回复",
    role: "客服人员",
  };
  const factsBody = (
    <div>
      {data.order_facts.length === 0 ? (
        <p>当前工单没有可引用的订单事实。</p>
      ) : (
        data.order_facts.map((fact) => (
          <div key={fact.label} className="section-space">
            <strong>{fact.label}</strong>
            <p>{fact.value}</p>
          </div>
        ))
      )}
    </div>
  );
  return (
    <DetailScreen
      screen={screen}
      parent={{ id: "C01", label: "客户服务", href: "#C01" }}
      primaryHref={`#C03?ticket=${encodeURIComponent(data.ticket_id)}`}
      sections={screen.sections}
      currentSection="C02"
      fields={fields}
      document={{
        tag: "订单事实与服务范围",
        title: data.subject,
        body: factsBody,
      }}
      timeline={data.events.map((event) => ({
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
          id: "C03",
          label: "编辑回复",
          href: `#C03?ticket=${encodeURIComponent(data.ticket_id)}`,
        },
        {
          id: "C04",
          label: "查看复核与外发条件",
          href: "#C04",
        },
      ]}
    />
  );
}

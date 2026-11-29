import { useState } from "react";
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
import {
  createReply,
  getTicket,
  type ReplyCreateInput,
  type TicketView,
} from "./api";
import { StateView, formatTime } from "./support";

export function ReplyEditPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const ticketId = params.get("ticket");
  const ticket = useQuery({
    queryKey: resourceKey(context, "support-ticket-edit", { ticketId }),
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
  return (
    <ReplyEditForm
      api={api}
      ticketId={ticketId}
      ticket={ticket.data}
      onSaved={(replyId) =>
        navigate(
          `/C04?ticket=${encodeURIComponent(ticketId)}&reply=${encodeURIComponent(replyId)}`,
        )
      }
      onCancel={() =>
        navigate(`/C02?ticket=${encodeURIComponent(ticketId)}`)
      }
    />
  );
}

function ReplyEditForm({
  api,
  ticketId,
  ticket,
  onSaved,
  onCancel,
}: {
  api: ScreenProps["api"];
  ticketId: string;
  ticket: TicketView;
  onSaved: (replyId: string) => void;
  onCancel: () => void;
}) {
  const latest = ticket.latest_reply;
  const [fields, setFields] = useState<FieldEntry[]>(() => [
    { name: "接收对象", value: `会员 ${ticket.member_name}` },
    { name: "原渠道", value: ticket.channel },
    { name: "回复正文", value: latest?.content ?? "" },
    {
      name: "本次修改依据",
      value: latest?.basis ?? `结合 ${ticket.order_facts_version ?? "当前订单事实"} 核对物流节点、金额和承诺窗口。`,
    },
  ]);
  const mutation = useMutation({
    mutationFn: (input: ReplyCreateInput) =>
      createReply(
        api,
        ticketId,
        input,
        `reply-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
    onSuccess: (reply) => onSaved(reply.reply_id),
  });
  const submit = () => {
    if (mutation.isPending) return;
    const content = String(
      fields.find((field) => field.name === "回复正文")?.value ?? "",
    ).trim();
    const basis = String(
      fields.find((field) => field.name === "本次修改依据")?.value ?? "",
    ).trim();
    if (!content) throw new Error("回复正文不能为空");
    if (!basis) throw new Error("本次修改依据不能为空");
    mutation.mutate({
      content,
      basis,
      facts: ticket.order_facts.map((fact) => ({
        label: fact.label,
        value: fact.value,
      })),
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
    screen_id: "C03",
    title: "答复编辑",
    module: "客户服务",
    layout: "form",
    fields,
    sections: [
      { id: "C02", label: "客服工单", href: "#C02" },
      { id: "C03", label: "答复编辑", href: "#C03" },
      { id: "C04", label: "答复发送确认", href: "#C04" },
    ],
    primary_action: "保存回复版本",
    role: "客服人员",
  };
  return (
    <>
      <FormScreen
        screen={screen}
        parent={{ id: "C02", label: "客服工单", href: `#C02?ticket=${encodeURIComponent(ticketId)}` }}
        sections={screen.sections}
        currentSection="C03"
        fields={fields}
        onFieldChange={change}
        onSubmit={submit}
        onCancel={onCancel}
        operator={ticket.assignee_name}
        updatedAt={formatTime(new Date().toISOString())}
        objectTitle={ticket.ticket_number}
        related={[
          {
            id: "C04",
            label: "进入回复复核",
            href: "#C04",
          },
        ]}
      />
      {ticket.order_facts.length > 0 ? (
        <section className="panel panel-pad section-space">
          <div className="panel-head">
            <h2>可引用事实</h2>
          </div>
          {ticket.order_facts.map((fact) => (
            <div key={fact.label}>
              <strong>{fact.label}</strong>
              <p>{fact.value}</p>
            </div>
          ))}
        </section>
      ) : null}
      {mutation.error ? <ErrorPanel error={mutation.error} /> : null}
      {mutation.isPending ? (
        <p className="caption" role="status">
          正在保存回复版本
        </p>
      ) : null}
    </>
  );
}

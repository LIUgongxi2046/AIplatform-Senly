import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ActionLink, Facts, PageHead, Panel } from "../../components/screen";
import { idempotencyKey, ingestFulfillmentEvent } from "./api";
import { formatTime, resolveFulfillment, StateView } from "./support";

export function FulfillmentDetailPage({ context, api, params }: ScreenProps) {
  const value = params.get("fulfillment");
  const query = useQuery({
    queryKey: resourceKey(context, "fulfillment-detail", { value }),
    queryFn: ({ signal }) => resolveFulfillment(api, value!, signal),
    enabled: value !== null,
  });
  const completeMutation = useMutation({
    mutationFn: () => {
      const current = query.data;
      if (!current) throw new Error("缺少履约单信息");
      const nextVersion = Number(current.source_version) + 1;
      return ingestFulfillmentEvent(
        api,
        current.fulfillment_id,
        {
          source_event_id: `WMS-COMPLETE-${current.document_number}-V${nextVersion}`,
          source_version: nextVersion,
          kind: "completed",
          occurred_at: new Date().toISOString(),
          detail: "门店全部实收完成且无未结差异，SIMULATED-WMS 确认履约完成",
          source_system: current.source_system,
          payload: { document_number: current.document_number },
        },
        idempotencyKey("fulfillment-complete"),
        new AbortController().signal,
      );
    },
    onSuccess: () => {
      void query.refetch();
    },
  });
  if (value === null)
    return (
      <StateView pending={false} error={new Error("缺少履约单号")}>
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
  const missing = Number(item.ordered_quantity) - Number(item.received_quantity);
  const latest = item.differences.at(-1);
  const differenceSearch = new URLSearchParams({
    fulfillment: item.fulfillment_number,
  });
  if (item.case_id) differenceSearch.set("case", item.case_id);
  return (
    <>
      <PageHead
        title="履约详情"
        back={{ id: "I10", label: "履约记录" }}
        actions={<ActionLink href="#I10" label="履约列表" />}
      />
      <div className="grid-two">
        <Panel title="原业务单据">
          <Facts
            fields={{
              履约单号: item.fulfillment_number,
              原请求: item.document_number,
              商品: item.product_name,
              商品编号: item.sku,
              接收门店: item.store_name,
              发出仓库: item.warehouse,
              申请数量: `${item.ordered_quantity} ${item.unit}`,
              发运数量: `${item.shipped_quantity} ${item.unit}`,
              实收数量: `${item.received_quantity} ${item.unit}`,
              业务状态: item.status_label,
              预计到达: formatTime(item.expected_arrival),
              质量检查: item.quality_note ?? item.quality_label,
              责任人: item.responsible_name,
              来源版本: `${item.source_system} · ${item.source_version}`,
            }}
          />
        </Panel>
        <Panel title="履约结果">
          <Facts
            fields={{
              差异数量: `${missing} ${item.unit}`,
              差异记录: item.differences.length,
              处理依据: latest?.reason ?? "等待门店核对",
              撤销申请: item.cancel_requested ? "已登记撤销申请" : "未申请",
              未完成项: item.open_difference_count,
              最后更新: formatTime(item.updated_at),
            }}
          />
          {item.differences.length > 0 ? (
            <div className="table-wrap section-space">
              <table>
                <thead>
                  <tr>
                    <th scope="col">差异编号</th>
                    <th scope="col">类型</th>
                    <th scope="col">数量</th>
                    <th scope="col">状态</th>
                    <th scope="col">责任人</th>
                  </tr>
                </thead>
                <tbody>
                  {item.differences.map((difference) => (
                    <tr key={difference.difference_id}>
                      <td>{difference.difference_number}</td>
                      <td>{difference.kind_label}</td>
                      <td>
                        {difference.quantity} {difference.unit}
                      </td>
                      <td>
                        <span className="pill amber">
                          {difference.status_label}
                        </span>
                      </td>
                      <td>{difference.responsible_name}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          <div className="form-actions section-space">
            {item.can_receive || item.can_apply_difference ? (
              <ActionLink
                href={`#I12?${differenceSearch.toString()}`}
                label="记录签收或差异"
                kind="button primary"
              />
            ) : (
              <p className="caption">
                当前履约单已经终止，不能登记新的签收或差异。
              </p>
            )}
            {item.status === "Received" && item.open_difference_count === 0 ? (
              <button
                type="button"
                className="button primary"
                disabled={completeMutation.isPending}
                onClick={() => completeMutation.mutate()}
              >
                {completeMutation.isPending
                  ? "正在确认完成..."
                  : "确认履约完成"}
              </button>
            ) : null}
          </div>
          {completeMutation.error ? (
            <p className="error-message" role="alert">
              {completeMutation.error instanceof Error
                ? completeMutation.error.message
                : "确认履约完成失败"}
            </p>
          ) : null}
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="处理进度">
          {item.events.length === 0 ? (
            <div className="empty">
              <p>当前履约单暂无处理事件。</p>
            </div>
          ) : (
            <ol className="timeline">
              {item.events
                .slice()
                .reverse()
                .map((event, index) => (
                  <li key={event.event_id}>
                    <span className="timeline-dot">
                      {item.events.length - index}
                    </span>
                    <div>
                      <div className="timeline-title">
                        <strong>{event.kind_label}</strong>
                        <time>{formatTime(event.occurred_at)}</time>
                      </div>
                      <p>{event.detail}</p>
                      <small className="caption">
                        源事件 {event.source_event_id} · 版本{" "}
                        {event.source_version}
                        {event.applied ? " · 已采用" : ` · ${event.ignore_reason ?? "未采用"}`}
                      </small>
                    </div>
                  </li>
                ))}
            </ol>
          )}
        </Panel>
      </div>
    </>
  );
}

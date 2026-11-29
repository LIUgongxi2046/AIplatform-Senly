import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ActionLink,
  Facts,
  PageHead,
  Panel,
} from "../../components/screen";
import {
  getBusinessAcceptance,
  idempotencyKey,
  listPartialCompletions,
  recordPartialCompletion,
} from "./api";
import { StateView } from "./support";

export function PartialCompletionPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runRef = params.get("run");
  const [selected, setSelected] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [verified, setVerified] = useState(false);
  const page = useQuery({
    queryKey: resourceKey(context, "fulfillment-partial", {}),
    queryFn: ({ signal }) => listPartialCompletions(api, { limit: 50 }, signal),
  });
  const acceptance = useQuery({
    queryKey: resourceKey(context, "fulfillment-partial-run", { runRef }),
    queryFn: ({ signal }) => getBusinessAcceptance(api, runRef!, signal),
    enabled: runRef !== null,
  });
  const current =
    page.data?.items.find((item) => item.fulfillment_id === selected) ??
    page.data?.items[0] ??
    null;
  const record = useMutation({
    mutationFn: () => {
      if (!current) throw new Error("当前没有可登记的履约单");
      return recordPartialCompletion(
        api,
        current.fulfillment_id,
        { reason: reason.trim(), verified },
        idempotencyKey("partial-completion"),
        new AbortController().signal,
      );
    },
    onSuccess: () => {
      void page.refetch();
    },
  });
  if (page.isPending || (runRef !== null && acceptance.isLoading))
    return <StateView pending error={null}>{null}</StateView>;
  if (page.error || (runRef !== null && acceptance.error))
    return (
      <StateView
        pending={false}
        error={page.error ?? acceptance.error ?? null}
      >
        {null}
      </StateView>
    );
  const data = page.data;
  const run = acceptance.data;
  const differenceHref = current
    ? `#I12?fulfillment=${encodeURIComponent(current.fulfillment_number)}${current.case_id ? `&case=${encodeURIComponent(current.case_id)}` : ""}`
    : "#I10";
  return (
    <>
      <PageHead
        title="履约与部分完成核查"
        back={{ id: "R02", label: "当前任务" }}
        actions={<ActionLink href="#R02" label="返回当前任务" />}
      />
      <div className="recovery-layout">
        <section className="panel panel-pad">
          <h2>部分工作已完成</h2>
          <p>
            保留已签收数量与差异记录，按同一履约单继续处理未完成部分。
          </p>
          <Facts
            fields={{
              来源任务: runRef ?? "当前任务未关联 Run",
              已登记履约单: data.items.length,
              待处理事项: data.pending_items.length,
              当前履约单: current?.fulfillment_number ?? "尚未取得",
              完成范围: current
                ? `${current.received_quantity} / ${current.ordered_quantity} ${current.unit}`
                : "尚未取得",
              未完成范围: current
                ? `${Number(current.ordered_quantity) - Number(current.received_quantity)} ${current.unit}`
                : "尚未取得",
              责任人: current?.responsible_name ?? "尚未取得",
              数据时点: data.as_of.slice(0, 16).replace("T", " "),
            }}
          />
          <form
            id="biz-recovery"
            onSubmit={(event) => {
              event.preventDefault();
              if (!current || record.isPending) return;
              record.mutate();
            }}
          >
            <div className="form-grid">
              <label className="field">
                履约单
                <select
                  name="fulfillment"
                  value={current?.fulfillment_id ?? ""}
                  onChange={(event) => setSelected(event.target.value)}
                  required
                >
                  {data.items.map((item) => (
                    <option key={item.fulfillment_id} value={item.fulfillment_id}>
                      {item.fulfillment_number}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field full">
                处理依据
                <textarea
                  name="reason"
                  rows={3}
                  required
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  placeholder="填写已核对的数量、差异或需继续处理的事项"
                />
              </label>
              <label className="review-checks">
                <input
                  type="checkbox"
                  name="verified"
                  checked={verified}
                  onChange={(event) => setVerified(event.target.checked)}
                  required
                />
                已核对当前履约单与未完成范围
              </label>
            </div>
            <div className="form-actions">
              <ActionLink href="#R02" label="返回当前任务" />
              <ActionLink
                href={differenceHref}
                label="前往原单差异处理"
                kind="button"
              />
              <button
                type="submit"
                className="button primary"
                disabled={!current || record.isPending}
              >
                登记部分完成处理
              </button>
            </div>
            {record.error ? (
              <p className="error-message" role="alert">
                {record.error instanceof Error
                  ? record.error.message
                  : "部分完成处理登记失败"}
              </p>
            ) : null}
          </form>
          {data.pending_items.length > 0 ? (
            <div className="saved-status" role="status">
              待处理：{data.pending_items.join("、")}
            </div>
          ) : null}
        </section>
        <aside>
          {run ? (
            <Panel title="任务当前状态">
              <Facts
                fields={{
                  执行: run.execution_label,
                  业务: run.business_label,
                  计量: run.metering_label,
                  审计: run.audit_label,
                }}
              />
            </Panel>
          ) : null}
          <Panel title="关联证据">
            <div className="related-links">
              <a className="related-link" href="#R07">任务审计记录</a>
              <a className="related-link" href="#I11">履约与差异</a>
              <a className="related-link" href="#I10">履约记录</a>
            </div>
          </Panel>
        </aside>
      </div>
      <div className="section-space">
        <Panel title="已登记履约单">
          {data.items.length === 0 ? (
            <div className="empty">
              <p>当前范围没有部分完成的履约单。</p>
              <ActionLink href="#I10" label="查看履约记录" />
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">履约单</th>
                    <th scope="col">业务对象</th>
                    <th scope="col">商品 / 门店</th>
                    <th scope="col">发运 / 接收</th>
                    <th scope="col">状态</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => (
                    <tr key={item.fulfillment_id}>
                      <td>{item.fulfillment_number}</td>
                      <td>{item.case_number ?? item.document_number}</td>
                      <td>
                        {item.product_name}
                        <small className="caption block">{item.store_name}</small>
                      </td>
                      <td>
                        {item.shipped_quantity} / {item.received_quantity}{" "}
                        {item.unit}
                      </td>
                      <td>
                        <span className="pill amber">{item.status_label}</span>
                      </td>
                      <td>
                        <button
                          type="button"
                          className="text-button"
                          onClick={() =>
                            navigate(
                              `/I12?fulfillment=${encodeURIComponent(item.fulfillment_number)}${item.case_id ? `&case=${encodeURIComponent(item.case_id)}` : ""}`,
                            )
                          }
                        >
                          查看原单差异
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </>
  );
}

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ActionLink,
  Facts,
  PageHead,
  Panel,
} from "../../components/screen";
import { confirmBusinessAcceptance, getBusinessAcceptance, idempotencyKey } from "./api";
import { formatTime, StateView } from "./support";

export function BusinessAcceptancePage({ context, api, params }: ScreenProps) {
  const runRef = params.get("run");
  const [reason, setReason] = useState("");
  const [verified, setVerified] = useState(false);
  const query = useQuery({
    queryKey: resourceKey(context, "fulfillment-acceptance", { runRef }),
    queryFn: ({ signal }) => getBusinessAcceptance(api, runRef!, signal),
    enabled: runRef !== null,
  });
  const confirm = useMutation({
    mutationFn: (view: { run_ref: string; request_id: string }) =>
      confirmBusinessAcceptance(
        api,
        {
          run_ref: view.run_ref,
          request_id: view.request_id,
          decision: "Accepted",
          reason: reason.trim(),
          verified,
        },
        idempotencyKey("acceptance"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      void query.refetch();
    },
  });
  if (runRef === null)
    return (
      <StateView pending={false} error={new Error("缺少任务编号")}>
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
  const view = query.data;
  const request = view.request;
  const acceptance = view.acceptance;
  const status =
    acceptance?.decision === "Accepted"
      ? "当前任务业务结果已确认"
      : acceptance?.decision === "Deferred"
        ? "当前任务业务结果已暂缓接收"
        : null;
  return (
    <>
      <PageHead
        title="业务结果核对"
        back={{ id: "R02", label: "当前任务" }}
        actions={<ActionLink href="#R02" label="返回当前任务" />}
      />
      <div className="recovery-layout">
        <section className="panel panel-pad">
          <h2>业务结果核对</h2>
          <p>
            按当前 Run、工作成果与接收回执确认业务结果，保留执行、业务、计量、审计各自状态。
          </p>
          <Facts
            fields={{
              来源任务: view.run_ref,
              业务标识: request?.case_number ?? "尚未关联业务对象",
              业务对象: request?.request_number ?? "尚未创建提交请求",
              当前请求: request?.request_number ?? "无提交请求",
              请求状态: request?.state_label ?? "无提交",
              幂等标识: request?.idempotency_key ?? "尚未创建",
              原业务单据: request?.document?.document_number ?? "尚无确认单据",
              证据引用: view.evidence_refs.join("、") || "尚未取得",
            }}
          />
          {request && view.can_confirm ? (
            <form
              id="biz-recovery"
              onSubmit={(event) => {
                event.preventDefault();
                if (confirm.isPending || request.request_id === null) return;
                confirm.mutate({
                  run_ref: view.run_ref,
                  request_id: request.request_id,
                });
              }}
            >
              <label className="field full">
                处理依据
                <textarea
                  name="reason"
                  rows={3}
                  required
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  placeholder="填写核对结果、接收记录或需补充的事项"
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
                已核对原系统与接收人记录
              </label>
              <div className="form-actions">
                <ActionLink href="#R02" label="返回当前任务" />
                <button
                  type="submit"
                  className="button primary"
                  disabled={confirm.isPending}
                >
                  确认业务接收
                </button>
              </div>
              {confirm.error ? (
                <p className="error-message" role="alert">
                  {confirm.error instanceof Error
                    ? confirm.error.message
                    : "确认业务接收失败"}
                </p>
              ) : null}
            </form>
          ) : (
            <div className="section-space">
              <p>
                {view.not_available_reason ??
                  (acceptance
                    ? `${acceptance.decision_label}：${acceptance.reason}`
                    : "当前任务没有可确认的已接收业务单据。")}
              </p>
              <div className="form-actions">
                <ActionLink href="#R02" label="返回当前任务" />
                {request ? (
                  <ActionLink
                    href={`#I08?request=${encodeURIComponent(request.request_id ?? "")}&case=${encodeURIComponent(request.case_number)}`}
                    label="查看原请求回执"
                  />
                ) : null}
              </div>
            </div>
          )}
          {status ? (
            <div className="saved-status" role="status">
              {status}
              {acceptance
                ? ` · ${acceptance.confirmed_name} · ${formatTime(acceptance.created_at)}`
                : ""}
            </div>
          ) : null}
        </section>
        <aside>
          <Panel title="任务当前状态">
            <Facts
              fields={{
                执行: view.execution_label,
                业务: view.business_label,
                计量: view.metering_label,
                审计: view.audit_label,
              }}
            />
          </Panel>
          <Panel title="关联证据">
            <div className="related-links">
              <a className="related-link" href="#R07">任务审计记录</a>
              <a className="related-link" href={request ? `#I08?request=${encodeURIComponent(request.request_id ?? "")}&case=${encodeURIComponent(request.case_number)}` : "#I08"}>原请求回执</a>
              <a className="related-link" href="#I11">履约与差异</a>
            </div>
          </Panel>
        </aside>
      </div>
      <div className="section-space">
        <Panel title="当前成果与审计证据">
          {view.evidence_refs.length === 0 ? (
            <p>当前任务尚未生成可交付成果。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">对象</th>
                    <th scope="col">状态</th>
                    <th scope="col">固定版本</th>
                    <th scope="col">核查入口</th>
                  </tr>
                </thead>
                <tbody>
                  {view.evidence_refs.map((reference) => (
                    <tr key={reference}>
                      <td>{reference}</td>
                      <td>
                        <span className="pill green">已登记</span>
                      </td>
                      <td>{view.run_ref}</td>
                      <td>
                        <ActionLink href="#R07" label="查看审计记录" kind="text-button" />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="form-actions section-space">
            <ActionLink href="#V05" label="核对完整性" />
            <ActionLink href="#R05" label="节点执行链路" />
            <ActionLink href="#U04" label="调用费用回执" />
          </div>
        </Panel>
      </div>
    </>
  );
}

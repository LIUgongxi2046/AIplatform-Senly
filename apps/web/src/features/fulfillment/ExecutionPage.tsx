import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ActionLink, Facts, PageHead, Panel } from "../../components/screen";
import { StatusPanel } from "../../components/States";
import { getExecution, idempotencyKey, queryDocument } from "./api";
import {
  EventTimeline,
  FlowSteps,
  formatTime,
  resolveSubmission,
  StateView,
} from "./support";

export function ExecutionPage({ context, api, params }: ScreenProps) {
  const requestId = params.get("request");
  const caseNumber = params.get("case");
  const [reason, setReason] = useState("");
  const [verified, setVerified] = useState(false);
  const query = useQuery({
    queryKey: resourceKey(context, "fulfillment-execution", {
      requestId,
      caseNumber,
    }),
    queryFn: async ({ signal }) => {
      const submission = await resolveSubmission(
        api,
        requestId,
        caseNumber,
        signal,
      );
      if (
        submission === null ||
        submission.request_id === null
      )
        return null;
      return getExecution(api, submission.request_id, signal);
    },
  });
  const requery = useMutation({
    mutationFn: (target: string) =>
      queryDocument(
        api,
        target,
        { reason: reason.trim() },
        idempotencyKey("query"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      void query.refetch();
    },
  });
  if (query.isPending) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  if (query.data === null)
    return (
      <StateView pending={false} error={null} empty>
        <p>当前业务尚未创建提交请求，无法读取执行记录。</p>
        <ActionLink
          href={
            caseNumber === null
              ? "#I07"
              : `#I07?case=${encodeURIComponent(caseNumber)}`
          }
          label="返回提交前核验"
        />
      </StateView>
    );
  const record = query.data;
  const view = record.request;
  const queryHref = `#I08?request=${encodeURIComponent(view.request_id ?? "")}&case=${encodeURIComponent(view.case_number)}`;
  return (
    <>
      <PageHead
        title="单据执行记录"
        back={{
          id: "I07",
          label: "业务单据提交",
          href: `#I07?case=${encodeURIComponent(view.case_number)}`,
        }}
        actions={
          <>
            <ActionLink href="#I01" label="返回异常列表" />
            <ActionLink
              href={`#I09?request=${encodeURIComponent(view.request_id ?? "")}&case=${encodeURIComponent(view.case_number)}`}
              label="查看回执证据"
              kind="button primary"
            />
          </>
        }
      />
      <FlowSteps current="I08" caseNumber={view.case_number} approvalId={view.approval_id} />
      <div className="grid-two section-space">
        <Panel title="请求与业务回执">
          <Facts
            fields={{
              原业务编号: view.document?.document_number ?? "尚无确认单据",
              原请求: view.request_number,
              请求状态: view.state_label,
              幂等标识: view.idempotency_key,
              提交次数: view.attempt_count,
              调用时间: formatTime(view.submitted_at),
              原系统回执: record.receipt?.evidence_ref ?? "待回执",
              业务状态: view.document?.state_label ?? "未进入履约",
              调用版本: view.document?.source_version ?? view.stock_source_version,
              审计状态:
                record.events.length > 0 ? "事件链已登记" : "尚未取得",
            }}
          />
          {view.state === "Unknown" || view.state === "Submitting" ? (
            <form
              id="biz-query-receipt"
              className="section-space"
              onSubmit={(event) => {
                event.preventDefault();
                if (view.request_id === null) return;
                requery.mutate(view.request_id);
              }}
            >
              <div className="form-grid">
                <label className="field full">
                  查询依据
                  <textarea
                    name="reason"
                    rows={3}
                    required
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    placeholder="按原业务键查询，不重新发起写入"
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
                  已核对当前请求与幂等键
                </label>
              </div>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={requery.isPending}
                >
                  查询原请求
                </button>
              </div>
              {requery.error ? (
                <p className="error-message" role="alert">
                  {requery.error instanceof Error
                    ? requery.error.message
                    : "查询失败"}
                </p>
              ) : null}
            </form>
          ) : view.document !== null ? (
            <div className="form-actions section-space">
              <ActionLink href="#I10" label="查看履约进度" kind="button" />
              <ActionLink
                href={`#I11?fulfillment=${encodeURIComponent(view.document.document_number)}&case=${encodeURIComponent(view.case_id)}`}
                label="查看履约详情"
                kind="button primary"
              />
            </div>
          ) : (
            <div className="form-actions section-space">
              <ActionLink
                href={`#I07?case=${encodeURIComponent(view.case_number)}`}
                label="返回提交前核验"
              />
            </div>
          )}
        </Panel>
        <Panel title="完整事件链">
          <EventTimeline events={record.events} />
          <div className="form-actions section-space">
            <ActionLink href={queryHref} label="刷新执行记录" />
          </div>
        </Panel>
      </div>
      {record.receipt === null ? (
        <div className="section-space">
          <StatusPanel state="waiting">
            <p>尚未取得原系统回执，执行记录保留全部已登记事件。</p>
          </StatusPanel>
        </div>
      ) : null}
    </>
  );
}

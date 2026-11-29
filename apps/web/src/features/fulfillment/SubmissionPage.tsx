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
import { idempotencyKey, preflightSubmission, submitDocument } from "./api";
import { CheckList, FlowSteps, formatTime, StateView } from "./support";

export function SubmissionPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const caseNumber = params.get("case");
  const runRef = params.get("run");
  const [reason, setReason] = useState("");
  const [verified, setVerified] = useState(false);
  const query = useQuery({
    queryKey: resourceKey(context, "fulfillment-preflight", { caseNumber }),
    queryFn: ({ signal }) => preflightSubmission(api, caseNumber!, signal),
    enabled: caseNumber !== null,
  });
  const submission = useMutation({
    mutationFn: (view: {
      approval_id: string;
      approval_parameter_digest: string;
    }) =>
      submitDocument(
        api,
        {
          case_number: caseNumber!,
          approval_id: view.approval_id,
          approval_parameter_digest: view.approval_parameter_digest,
          reason: reason.trim(),
          verified,
          run_ref: runRef,
        },
        idempotencyKey("submission"),
        new AbortController().signal,
      ),
    onSuccess: (view) => {
      const search = new URLSearchParams();
      if (view.request_id) search.set("request", view.request_id);
      search.set("case", view.case_number);
      if (view.run_ref) search.set("run", view.run_ref);
      navigate(`/I08?${search.toString()}`);
    },
  });
  if (caseNumber === null)
    return (
      <StateView pending={false} error={new Error("缺少业务对象编号")}>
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
  const approvalHref = `#I06?approval=${encodeURIComponent(view.approval_id)}&case=${encodeURIComponent(view.case_id)}`;
  const requestNumber = view.request_id ? view.request_number : "尚未创建";
  const blocking = view.state === "Unknown" || view.state === "Rejected" || view.state === "Failed";
  return (
    <>
      <PageHead
        title="业务单据提交"
        back={{ id: "I06", label: "审批详情", href: approvalHref }}
        actions={<ActionLink href="#I01" label="返回异常列表" />}
      />
      <FlowSteps current="I07" caseNumber={view.case_number} approvalId={view.approval_id} />
      <div className="configuration section-space">
        <section>
          <Panel title="提交前核验">
            <CheckList checks={view.checks} />
          </Panel>
          <Panel title="原系统提交">
            <Facts
              fields={{
                原审批: view.approval_number,
                商品: view.product_name,
                批准数量: `${view.quantity} ${view.unit}`,
                当前可用: `${view.current_stock} ${view.current_stock_unit}`,
                接收门店: view.store_name,
                请求编号: requestNumber,
                审批有效性: view.approval_status_label,
                参数一致性:
                  view.approval_parameter_digest === view.parameter_digest
                    ? "通过"
                    : "参数已变化",
                幂等标识: view.request_id ? view.idempotency_key : "将在提交时生成",
                已提交次数: view.attempt_count,
                提交时点: formatTime(view.submitted_at),
              }}
            />
            {view.state === "Prepared" && view.can_submit ? (
              <form
                id="biz-submit"
                className="section-space"
                onSubmit={(event) => {
                  event.preventDefault();
                  submission.mutate({
                    approval_id: view.approval_id,
                    approval_parameter_digest: view.approval_parameter_digest,
                  });
                }}
              >
                <div className="form-grid">
                  <label className="field full">
                    处理依据
                    <textarea
                      name="reason"
                      rows={3}
                      required
                      value={reason}
                      onChange={(event) => setReason(event.target.value)}
                      placeholder="填写核对结果、审批依据或需要说明的事项"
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
                    已核对当前审批、参数版本与实时库存
                  </label>
                </div>
                <div className="form-actions">
                  <ActionLink href={approvalHref} label="返回审批详情" />
                  <button
                    type="submit"
                    className="button primary"
                    disabled={submission.isPending}
                  >
                    确认提交
                  </button>
                </div>
                {submission.error ? (
                  <p className="error-message" role="alert">
                    {submission.error instanceof Error
                      ? submission.error.message
                      : "提交失败"}
                  </p>
                ) : null}
              </form>
            ) : view.state === "Unknown" || view.state === "Submitting" ? (
              <div className="form-actions section-space">
                <p className="caption">
                  {view.state === "Submitting"
                    ? "已登记提交请求，等待原系统回执。可以查询同一请求。"
                    : "写入结果未知，仅按原请求查询，不重新发起提交。"}
                </p>
                <ActionLink
                  href={`#I08?request=${encodeURIComponent(view.request_id ?? "")}&case=${encodeURIComponent(view.case_number)}`}
                  label="查询原请求回执"
                  kind="button primary"
                />
              </div>
            ) : view.state === "Accepted" ? (
              <div className="form-actions section-space">
                <p className="caption">
                  {view.duplicate
                    ? "已定位原请求，没有重复提交。"
                    : "原系统已接收当前请求。"}
                </p>
                <ActionLink
                  href={`#I08?request=${encodeURIComponent(view.request_id ?? "")}&case=${encodeURIComponent(view.case_number)}`}
                  label="查看执行记录"
                  kind="button primary"
                />
              </div>
            ) : blocking ? (
              <div className="section-space">
                <p className="error-message" role="alert">
                  {view.last_error_code ?? view.state_label}
                  {view.last_error_message ? ` · ${view.last_error_message}` : ""}
                </p>
                <div className="form-actions">
                  <ActionLink href={approvalHref} label="处理审批" kind="button primary" />
                </div>
              </div>
            ) : (
              <div className="form-actions section-space">
                <p className="caption">
                  核验通过后才能提交。
                  {view.checks.find((check) => !check.passed)?.name
                    ? `当前待处理项：${view.checks.find((check) => !check.passed)?.name}。`
                    : ""}
                </p>
                <ActionLink href={approvalHref} label="处理审批" kind="button primary" />
              </div>
            )}
          </Panel>
        </section>
        <aside>
          <Panel title="当前对象">
            <div className="context-object">
              <strong>{view.product_name}</strong>
            </div>
            <Facts
              fields={{
                业务对象: view.case_number,
                来源版本: view.stock_source_version,
                单价: view.unit_price,
                金额: view.amount,
                审批人: view.approver_name,
                审批有效期: formatTime(view.approval_valid_until),
              }}
            />
          </Panel>
          <Panel title="关联记录">
            <div className="related-links">
              <a className="related-link" href="#I08">单据执行记录</a>
              <a className="related-link" href="#I09">单据回执证据</a>
              <a className="related-link" href="#I10">履约跟进</a>
            </div>
          </Panel>
        </aside>
      </div>
    </>
  );
}

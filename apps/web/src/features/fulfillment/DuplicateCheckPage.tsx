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
  getDuplicateCheck,
  idempotencyKey,
  listBusinessObjects,
  recordDuplicateCheck,
} from "./api";
import { formatTime, recoveryDescription, StateView } from "./support";

export function DuplicateCheckPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runRef = params.get("run");
  const requestedId = params.get("request");
  const [reason, setReason] = useState("");
  const [verified, setVerified] = useState(false);
  const acceptance = useQuery({
    queryKey: resourceKey(context, "fulfillment-duplicate-run", { runRef }),
    queryFn: ({ signal }) => getBusinessAcceptance(api, runRef!, signal),
    enabled: runRef !== null,
  });
  const objects = useQuery({
    queryKey: resourceKey(context, "fulfillment-business-objects", {}),
    queryFn: ({ signal }) => listBusinessObjects(api, { limit: 8 }, signal),
  });
  const requestId =
    requestedId ?? acceptance.data?.request?.request_id ?? null;
  const duplicate = useQuery({
    queryKey: resourceKey(context, "fulfillment-duplicate-check", { requestId }),
    queryFn: ({ signal }) => getDuplicateCheck(api, requestId!, signal),
    enabled: requestId !== null,
  });
  const record = useMutation({
    mutationFn: () =>
      recordDuplicateCheck(
        api,
        requestId!,
        { reason: reason.trim(), verified },
        idempotencyKey("duplicate-check"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      void duplicate.refetch();
    },
  });
  if (objects.isPending || (runRef !== null && acceptance.isLoading))
    return <StateView pending error={null}>{null}</StateView>;
  if (objects.error || (runRef !== null && acceptance.error))
    return (
      <StateView
        pending={false}
        error={objects.error ?? acceptance.error ?? null}
      >
        {null}
      </StateView>
    );
  if (requestId !== null && duplicate.isLoading)
    return <StateView pending error={null}>{null}</StateView>;
  if (requestId !== null && duplicate.error)
    return (
      <StateView pending={false} error={duplicate.error}>
        {null}
      </StateView>
    );
  const detail = duplicate.data;
  const request = detail?.request;
  const run = acceptance.data;
  return (
    <>
      <PageHead
        title="重复请求核查"
        back={{ id: "R02", label: "当前任务" }}
        actions={<ActionLink href="#R02" label="返回当前任务" />}
      />
      <div className="recovery-layout">
        <section className="panel panel-pad">
          <h2>重复请求核查</h2>
          <p>{recoveryDescription(detail?.duplicate ?? false)}</p>
          <Facts
            fields={{
              来源任务: runRef ?? "当前任务未关联 Run",
              业务标识: request?.case_number ?? "尚未定位业务对象",
              当前请求: request?.request_number ?? "无提交请求",
              请求状态: request?.state_label ?? "无提交",
              幂等标识: request?.idempotency_key ?? "待原业务创建请求",
              提交次数: detail?.write_attempts ?? 0,
              相同幂等键记录: detail?.same_key_count ?? 0,
              原业务单据:
                detail?.documents[0]?.document_number ?? "尚无确认单据",
              参数指纹: request?.parameter_digest ?? "尚未取得",
              重复判定: detail?.duplicate ? "存在重复请求" : "未发现重复提交",
            }}
          />
          <form
            id="biz-recovery"
            onSubmit={(event) => {
              event.preventDefault();
              if (requestId === null || record.isPending) return;
              record.mutate();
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
                placeholder="填写核对结果、幂等键或需补充的事项"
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
              已核对当前对象、幂等键与既有请求
            </label>
            <div className="form-actions">
              <ActionLink href="#I01" label="查看库存业务列表" />
              {request ? (
                <ActionLink
                  href={`#I08?request=${encodeURIComponent(request.request_id ?? "")}&case=${encodeURIComponent(request.case_number)}`}
                  label="查看当前原请求回执"
                />
              ) : null}
              <button
                type="submit"
                className="button primary"
                disabled={requestId === null || record.isPending}
                title={
                  requestId === null
                    ? "先选择已登记提交请求的业务对象"
                    : undefined
                }
              >
                核查重复请求
              </button>
            </div>
            {requestId === null ? (
              <p className="caption">
                当前 Run 没有原提交请求。选择业务对象并定位原请求后才能执行重复请求核查。
              </p>
            ) : null}
            {record.error ? (
              <p className="error-message" role="alert">
                {record.error instanceof Error
                  ? record.error.message
                  : "核查记录保存失败"}
              </p>
            ) : null}
          </form>
          {detail && detail.records.length > 0 ? (
            <div className="saved-status" role="status">
              {detail.records.at(-1)?.result} ·{" "}
              {formatTime(detail.records.at(-1)?.created_at ?? null)}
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
              <a className="related-link" href="#I08">原请求回执</a>
              <a className="related-link" href="#I11">履约与差异</a>
            </div>
          </Panel>
        </aside>
      </div>
      <div className="section-space">
        <Panel title="定位原业务对象">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">业务对象</th>
                  <th scope="col">门店 / 商品</th>
                  <th scope="col">提交情况</th>
                  <th scope="col">状态</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {objects.data.items.map((item) => (
                  <tr key={item.case_number}>
                    <td>{item.case_number}</td>
                    <td>
                      {item.store_name}
                      <small className="caption block">{item.product_name}</small>
                    </td>
                    <td>{item.request_id ? "已登记请求" : "尚未送审"}</td>
                    <td>
                      <span className="pill blue">{item.state_label}</span>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => {
                          if (!item.request_id) return;
                          const search = new URLSearchParams({
                            request: item.request_id,
                          });
                          if (runRef) search.set("run", runRef);
                          navigate(`/L18?${search.toString()}`);
                        }}
                      >
                        核查此对象
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="form-actions">
            <ActionLink href="#I01" label="查看库存业务列表" />
          </div>
        </Panel>
      </div>
      {detail && detail.records.length > 0 ? (
        <div className="section-space">
          <Panel title="重复请求核查记录">
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">记录编号</th>
                    <th scope="col">处理依据</th>
                    <th scope="col">处理结果</th>
                    <th scope="col">处理人</th>
                    <th scope="col">处理时间</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.records.map((entry) => (
                    <tr key={entry.record_id}>
                      <td>{entry.record_id}</td>
                      <td>{entry.reason}</td>
                      <td>{entry.result}</td>
                      <td>{entry.actor_name}</td>
                      <td>{formatTime(entry.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      ) : null}
    </>
  );
}

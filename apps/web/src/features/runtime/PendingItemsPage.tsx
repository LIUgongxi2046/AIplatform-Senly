import { useEffect, useRef, useState } from "react";
import { useStore } from "zustand";
import type { OriginalWriteView } from "@senly/contracts";
import type { ActionResult } from "@senly/contracts/tools";
import type { ScreenProps } from "../../app/SenlyApplication";
import { contextStore, permitted } from "../../app/context";
import { ActionLink, Facts, PageHead, Panel } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import { checked, validator } from "../../lib/schema";
import {
  getSubmission,
  listFulfillments,
  type SubmissionView,
} from "../fulfillment/api";
import {
  getOriginalWrite,
  listRunWaits,
  listWaits,
  readResult,
  reconcileOriginalWrite,
  type WaitView,
} from "./api";
import { stateLabel, useLoad } from "./common";

const title = "未知提交结果核查";
const toolSchema = "urn:senly:lld:tools:1.0.0";

function OriginalWriteTable({
  items,
  selected,
  submission,
}: {
  items: WaitView[];
  selected?: OriginalWriteView;
  submission?: SubmissionView | null;
}) {
  return (
    <div className="cap4-supplement section-space">
      <Panel title="定位原业务对象">
        <div className="table-wrap">
          <table className="cap4-table">
            <thead>
              <tr>
                {["业务对象", "门店 / 商品", "提交情况", "状态", "操作"].map(
                  (label) => (
                    <th key={label} scope="col">
                      {label}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {items.map((item) => {
                const current =
                  selected?.wait_id === item.wait_id ? submission : null;
                const params = new URLSearchParams({
                  run: item.run_id,
                  wait: item.wait_id,
                });
                const label =
                  selected?.wait_id === item.wait_id
                    ? {
                        Unknown: "待核查",
                        Succeeded: "已确认成功",
                        NotExecuted: "确认未执行",
                      }[selected.status]
                    : item.status === "Resolved"
                      ? "已核查"
                      : "待核查";
                return (
                  <tr key={item.wait_id}>
                    <td>{current?.case_number ?? item.object_id}</td>
                    <td>
                      {current
                        ? `${current.store_name} / ${current.product_name} · ${current.sku}`
                        : "尚未取得"}
                    </td>
                    <td>{current?.request_number ?? "已登记原请求"}</td>
                    <td>
                      <span className="pill">{label}</span>
                    </td>
                    <td>
                      <ActionLink
                        href={`#L17?${params}`}
                        label="核查此对象"
                        kind="text-button"
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {items.length === 0 && (
          <StatusPanel state="empty">当前范围没有待核查的原请求。</StatusPanel>
        )}
        <div className="form-actions">
          <ActionLink href="#I01" label="查看库存业务列表" />
        </div>
      </Panel>
    </div>
  );
}

function OriginalWriteForm({
  api,
  context,
  initial,
  items,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  initial: OriginalWriteView;
  items: WaitView[];
}) {
  const [view, setView] = useState(initial);
  const [reason, setReason] = useState(initial.reason ?? "");
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [showResult, setShowResult] = useState(false);
  const request = useRef<AbortController | null>(null);
  const submission = useRef<{ version: string; reason: string; key: string }>(
    null,
  );
  useEffect(() => () => request.current?.abort(), []);
  const result = useLoad(
    async (signal) => {
      if (!showResult || !view.result_ref) return null;
      const stored = await readResult(api, view.result_ref, signal);
      if (
        stored.result_ref !== view.result_ref ||
        stored.schema_id !== `${toolSchema}#/$defs/ActionResult`
      )
        throw new Error("回执结果与原请求核查记录不一致");
      const content = checked(
        validator<ActionResult>(toolSchema, "ActionResult"),
        stored.content,
      );
      if (content.action_id !== view.object_id)
        throw new Error("回执结果与原业务对象不一致");
      return content;
    },
    [api, showResult, view.result_ref, view.object_id],
  );

  const run = encodeURIComponent(view.run_id);
  const { environment_id, organization_id } = context;
  const session = useStore(contextStore.store, (state) => state.session);
  const associated =
    view.source_ref === `fulfillment_request/${view.object_id}`;
  const hasGrant = (resource: string, action: string) =>
    session?.capabilities.some(
      ({ resource_id, action: grantedAction, purpose }) =>
        resource_id === resource &&
        grantedAction === action &&
        (context.purpose == null || purpose === context.purpose) &&
        permitted(session, context, resource, action, purpose),
    ) ?? false;
  const canReadSubmission =
    hasGrant(view.object_id, "fulfillment.submission.read") ||
    hasGrant(organization_id, "fulfillment.submission.read");
  const canReadFulfillment = hasGrant(
    organization_id,
    "fulfillment.record.read",
  );
  const business = useLoad(
    async (signal) => {
      if (!associated || !canReadSubmission) return null;
      const original = await getSubmission(api, view.object_id, signal);
      if (
        original.request_id !== view.object_id ||
        original.run_ref !== view.run_id ||
        original.parameter_digest !== view.parameter_hash ||
        original.environment_id !== environment_id ||
        original.organization_id !== organization_id
      )
        throw new Error("原业务请求与当前等待范围不一致");
      return original;
    },
    [
      api,
      environment_id,
      organization_id,
      associated,
      canReadSubmission,
      view.object_id,
      view.parameter_hash,
      view.run_id,
      view.run_version,
    ],
  );
  const linkedSubmission =
    canReadSubmission && business.status === "ready" ? business.data : null;
  const document = linkedSubmission?.document;
  const fulfillment = useLoad(
    async (signal) => {
      if (!canReadFulfillment || !document || !linkedSubmission) return null;
      let cursor: string | undefined;
      do {
        const page = await listFulfillments(
          api,
          { query: document.document_number, cursor, limit: 50 },
          signal,
        );
        const original = page.items.find(
          (item) =>
            item.document_id === document.document_id &&
            item.request_id === linkedSubmission.request_id &&
            item.environment_id === environment_id &&
            item.organization_id === organization_id,
        );
        if (original) return original.fulfillment_id;
        cursor = page.next_cursor ?? undefined;
      } while (cursor);
      return null;
    },
    [
      api,
      document,
      linkedSubmission,
      canReadFulfillment,
      environment_id,
      organization_id,
    ],
  );
  const known = view.status !== "Unknown";
  const status = {
    Unknown: "结果未知",
    Succeeded: "原写入已确认成功",
    NotExecuted: "来源确认未执行",
  }[view.status];

  function submit() {
    const basis = reason.trim();
    if (!basis || known || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    if (
      submission.current?.version !== view.run_version ||
      submission.current.reason !== basis
    ) {
      submission.current = {
        version: view.run_version,
        reason: basis,
        key: crypto.randomUUID(),
      };
    }
    const { key } = submission.current;
    setBusy(true);
    setError(null);
    setFeedback("");
    async function query() {
      try {
        await reconcileOriginalWrite(api, view, basis, key, controller.signal);
        const saved = await getOriginalWrite(
          api,
          view.run_id,
          view.wait_id,
          controller.signal,
        );
        if (!controller.signal.aborted) {
          setView(saved);
          if (saved.reason !== null) setReason(saved.reason);
          if (saved.status === "Unknown") {
            setFeedback("来源尚未提供确定回执，原请求仍待核查。");
            submission.current = null;
          }
        }
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure);
        if (failure instanceof ApiError && failure.status === 409) {
          await getOriginalWrite(
            api,
            view.run_id,
            view.wait_id,
            controller.signal,
          ).then(
            (current) => {
              if (controller.signal.aborted) return;
              setView(current);
              if (current.reason !== null) setReason(current.reason);
            },
            (readFailure: unknown) => {
              if (!controller.signal.aborted) setError(readFailure);
            },
          );
        }
      } finally {
        if (!controller.signal.aborted) {
          request.current = null;
          setBusy(false);
        }
      }
    }
    void query();
  }

  if (error instanceof ApiError && error.status === 403)
    return <ErrorPanel error={error} title="当前没有原请求核查权限" />;
  if (error instanceof ApiError && error.status === 401)
    return <ErrorPanel error={error} />;

  return (
    <>
      <PageHead
        title={title}
        actions={<ActionLink href={`#R02?run=${run}`} label="返回当前任务" />}
      />
      <div className="recovery-layout">
        <section className="panel panel-pad">
          <h2>{title}</h2>
          <p>结果未知时，通过原请求引用向来源系统查询回执。</p>
          <Facts
            fields={{
              来源任务: view.run_id,
              原请求: view.source_ref,
              业务对象: view.object_id,
              申请状态: status,
              对象版本: view.object_version,
              参数摘要: view.parameter_hash,
              恢复批准: view.safe_retry_approval_ref ?? "无",
            }}
          />
          <form
            id="biz-recovery"
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="form-grid">
              <label className="field full">
                处理依据
                <textarea
                  name="reason"
                  aria-label="处理依据"
                  rows={3}
                  required
                  maxLength={2000}
                  value={reason}
                  readOnly={known}
                  disabled={busy}
                  placeholder="填写核对结果、资料来源或需补充的事项"
                  onChange={(event) => setReason(event.target.value)}
                />
              </label>
            </div>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={busy || known}
              >
                {busy ? "正在查询" : "查询原请求回执"}
              </button>
            </div>
          </form>
          {error !== null && <ErrorPanel error={error} />}
          {(known || feedback) && (
            <div className="saved-status" role="status">
              {known
                ? `${status}${view.late ? "，已登记迟到回执" : ""}`
                : feedback}
            </div>
          )}
        </section>
        <aside>
          <Panel title="任务当前状态">
            <Facts
              fields={{
                执行: stateLabel(view.run_state),
                业务: view.business_state ?? "尚未取得业务状态",
                计量: view.metering_state,
                审计: view.audit_state,
              }}
            />
          </Panel>
          <Panel title="关联证据">
            <ActionLink href={`#R08?run=${run}`} label="任务状态与审计依据" />
            <ActionLink
              href={`#R07?run=${run}&return=${encodeURIComponent(`#L17?run=${run}&wait=${view.wait_id}`)}`}
              label="任务审计记录"
            />
            {business.status === "error" && (
              <ErrorPanel error={business.error} />
            )}
            {associated && !canReadSubmission && (
              <StatusPanel state="denied">
                <p>当前没有原业务请求读取权限。</p>
              </StatusPanel>
            )}
            {linkedSubmission && (
              <>
                <Facts
                  fields={{
                    原申请: linkedSubmission.request_number,
                    原业务单据: document?.document_number ?? "尚未取得",
                  }}
                />
                <ActionLink
                  href={`#I08?request=${encodeURIComponent(view.object_id)}`}
                  label="查看原请求回执"
                />
              </>
            )}
            {fulfillment.status === "error" && (
              <ErrorPanel error={fulfillment.error} />
            )}
            {canReadFulfillment &&
              document &&
              fulfillment.status === "ready" &&
              fulfillment.data && (
                <ActionLink
                  href={`#I11?fulfillment=${encodeURIComponent(fulfillment.data)}`}
                  label="履约与差异"
                />
              )}
            {view.resolution_ref && (
              <Facts fields={{ 原请求回执: view.resolution_ref }} />
            )}
            {view.result_ref && (
              <button
                type="button"
                className="button"
                onClick={() => setShowResult(!showResult)}
              >
                {showResult ? "收起回执内容" : "读取回执内容"}
              </button>
            )}
            {showResult && result.status === "loading" && (
              <StatusPanel state="loading" />
            )}
            {showResult && result.status === "error" && (
              <ErrorPanel error={result.error} />
            )}
            {showResult && result.status === "ready" && result.data && (
              <Facts
                fields={{
                  来源结果: result.data.source_state ?? "尚未取得",
                  来源版本: result.data.source_version ?? "尚未取得",
                  结果版本: result.data.version,
                  回执引用: result.data.receipt_refs.join("、"),
                }}
              />
            )}
          </Panel>
        </aside>
      </div>
      <OriginalWriteTable
        items={items}
        selected={view}
        submission={linkedSubmission}
      />
    </>
  );
}

function OriginalWrite({
  api,
  context,
  run,
  wait,
  items,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  run: string;
  wait: string;
  items?: WaitView[];
}) {
  const data = useLoad(
    async (signal) => {
      const [view, related] = await Promise.all([
        getOriginalWrite(api, run, wait, signal),
        items ?? listRunWaits(api, run, signal).then((page) => page.items),
      ]);
      return {
        view,
        items: related.filter((item) => item.kind === "UNKNOWN_WRITE"),
      };
    },
    [api, run, wait, items],
  );
  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") {
    if (data.error instanceof ApiError && data.error.status === 403)
      return <ErrorPanel error={data.error} title="当前没有原请求核查权限" />;
    return <ErrorPanel error={data.error} />;
  }
  return (
    <OriginalWriteForm
      api={api}
      context={context}
      initial={data.data.view}
      items={data.data.items}
    />
  );
}

function OriginalWriteList({
  api,
  context,
  run,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  run: string | null;
}) {
  const [cursor, setCursor] = useState<string | null>(null);
  const waits = useLoad(
    (signal) =>
      run
        ? listRunWaits(api, run, signal)
        : listWaits(api, signal, {
            kind: "UNKNOWN_WRITE",
            status: "Pending",
            cursor,
          }),
    [api, run, cursor],
  );
  if (waits.status === "loading") return <StatusPanel state="loading" />;
  if (waits.status === "error") return <ErrorPanel error={waits.error} />;
  const items = waits.data.items.filter(
    (item) => item.kind === "UNKNOWN_WRITE",
  );
  const [first] = items;
  if (run && first && items.length === 1)
    return (
      <OriginalWrite
        key={first.wait_id}
        api={api}
        context={context}
        run={run}
        wait={first.wait_id}
        items={waits.data.items}
      />
    );
  return (
    <>
      <PageHead
        title="待处理事项"
        actions={
          run && (
            <ActionLink
              href={`#R02?run=${encodeURIComponent(run)}`}
              label="返回当前任务"
            />
          )
        }
      />
      <Panel title="未知提交结果">
        <p>选择已登记的业务对象并查询原请求。</p>
        {(cursor || waits.data.next_cursor) && (
          <div className="form-actions">
            {cursor && (
              <button
                type="button"
                className="button"
                onClick={() => setCursor(null)}
              >
                返回首页
              </button>
            )}
            {waits.data.next_cursor && (
              <button
                type="button"
                className="button"
                onClick={() => setCursor(waits.data.next_cursor)}
              >
                下一页
              </button>
            )}
          </div>
        )}
      </Panel>
      <OriginalWriteTable items={items} />
    </>
  );
}

export default function PendingItemsPage({
  api,
  context,
  params,
}: ScreenProps) {
  const run = params.get("run");
  const wait = params.get("wait");
  if (run && wait)
    return (
      <OriginalWrite
        key={`${run}:${wait}`}
        api={api}
        context={context}
        run={run}
        wait={wait}
      />
    );
  return (
    <OriginalWriteList
      key={run ?? "all"}
      api={api}
      context={context}
      run={run}
    />
  );
}

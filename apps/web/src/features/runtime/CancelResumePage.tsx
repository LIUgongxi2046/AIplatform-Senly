import { useEffect, useRef, useState } from "react";
import type { RunView } from "@senly/contracts";
import type { ScreenProps } from "../../app/SenlyApplication";
import { routeHref } from "../../app/routes";
import {
  ActionLink,
  Facts,
  PageHead,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { cancelRun, getSnapshot } from "./api";
import { openScreen, runFields, stateLabel, useLoad } from "./common";

const continuable = new Set(["Failed", "Expired", "Cancelled"]);

type DebugHistory = { project: string; application: string };

function debugHistoryHref(history: DebugHistory, run_id: string) {
  return `#${routeHref("F10", new URLSearchParams({ ...history, devrun: run_id }))}`;
}

function assertLinked(original: RunView, child: RunView) {
  if (
    child.run_id === original.run_id ||
    child.resumed_from_run_id !== original.run_id ||
    child.initiator_id !== original.initiator_id ||
    child.environment_id !== original.environment_id ||
    child.organization_id !== original.organization_id ||
    child.manifest_id !== original.manifest_id
  ) {
    throw new Error("关联任务回执与原任务不一致");
  }
}

function RunActionPanel({
  initial,
  api,
  detail,
  debugHistory,
}: {
  initial: RunView;
  api: ScreenProps["api"];
  detail: string;
  debugHistory: DebugHistory | null;
}) {
  const [run, setRun] = useState(initial);
  const [operation, setOperation] = useState("cancel");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [receipt, setReceipt] = useState<RunView | null>(null);
  const pending = useRef(false);
  const key = useRef<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);

  const canContinue = continuable.has(run.execution_state);
  const closed =
    canContinue || ["Succeeded", "Rejected"].includes(run.execution_state);
  const recovery = useLoad(
    async (signal) => {
      if (!canContinue) return null;
      const existing = await api.readContinuation(run.run_id, signal);
      if (existing) assertLinked(run, existing);
      return existing;
    },
    [api, run, canContinue],
  );
  const associated =
    receipt ?? (recovery.status === "ready" ? recovery.data : null);
  const mode = canContinue ? "resume" : operation;
  const submit = () => {
    if (pending.current || associated || (closed && !canContinue)) return;
    if (mode === "review") {
      openScreen("R03", { run: run.run_id });
      return;
    }
    if (!reason.trim()) return;
    pending.current = true;
    setBusy(true);
    setError(null);
    const request = new AbortController();
    controller.current = request;
    key.current ??= crypto.randomUUID();
    const requestKey = key.current;
    const execute = async () => {
      if (mode === "cancel") {
        const cancelled = await cancelRun(
          api,
          run.run_id,
          run.version,
          reason.trim(),
          requestKey,
          request.signal,
        );
        if (
          cancelled.run_id !== run.run_id ||
          cancelled.execution_state !== "Cancelled"
        )
          throw new Error("取消回执与当前任务不一致");
        return { current: cancelled, child: null };
      }
      const accepted = await api.continueRun(
        run.run_id,
        { expected_version: run.version, reason: reason.trim() },
        requestKey,
        request.signal,
      );
      assertLinked(run, accepted);
      const saved = await api.readContinuation(run.run_id, request.signal);
      if (!saved || saved.run_id !== accepted.run_id)
        throw new Error("无法回读原任务的关联回执");
      assertLinked(run, saved);
      return { current: run, child: saved };
    };
    void execute().then(
      ({ current, child }) => {
        if (request.signal.aborted) return;
        setReceipt(child);
        setRun(current);
        setReason("");
        key.current = null;
        pending.current = false;
        setBusy(false);
      },
      (failure: unknown) => {
        if (request.signal.aborted) return;
        setError(failure);
        pending.current = false;
        setBusy(false);
      },
    );
  };

  const canSubmit = !closed || (canContinue && recovery.status === "ready");
  const locked = busy || (error !== null && key.current !== null);
  return (
    <>
      <div className="state-strip" aria-label="任务四项状态">
        <Pill value={`执行：${stateLabel(run.execution_state)}`} />
        <Pill
          value={`业务：${run.business_state.state ?? "尚未取得业务状态"}`}
        />
        <Pill value={`计量：${run.metering_state}`} />
        <Pill value={`审计：${run.audit_state}`} />
        <ActionLink
          href={`#R08?run=${run.run_id}`}
          label="核查状态"
          kind="text-button"
        />
      </div>
      <div className="object-line">
        <strong>{run.run_id}</strong>
        <span>{run.manifest_id}</span>
      </div>
      <div className="configuration section-space">
        <Panel title="任务处理">
          <Facts fields={runFields(run)} />
          {run.execution_state === "Cancelled" && (
            <p>任务已经取消，已产生的原结果保留，未开始的步骤停止。</p>
          )}
          {error !== null && <ErrorPanel error={error} />}
          {canContinue && recovery.status === "loading" && (
            <StatusPanel state="loading" />
          )}
          {canContinue && recovery.status === "error" && (
            <ErrorPanel error={recovery.error} />
          )}
          {associated ? (
            <div role="status">
              <p>已登记关联任务</p>
              <Facts
                fields={{
                  新任务编号: associated.run_id,
                  继续自: run.run_id,
                  当前状态: stateLabel(associated.execution_state),
                }}
              />
              <ActionLink
                href={
                  debugHistory
                    ? debugHistoryHref(debugHistory, associated.run_id)
                    : `#${routeHref("R02", new URLSearchParams({ run: associated.run_id }))}`
                }
                label={debugHistory ? "查看关联调试" : "查看关联任务"}
              />
            </div>
          ) : canSubmit ? (
            <form
              id="biz-run-action"
              onSubmit={(event) => {
                event.preventDefault();
                submit();
              }}
            >
              <div className="form-grid">
                <label className="field">
                  处理方式
                  <select
                    name="operation"
                    value={mode}
                    disabled={locked}
                    onChange={(event) => setOperation(event.target.value)}
                  >
                    {canContinue ? (
                      <option value="resume">创建关联新任务，保留原终态</option>
                    ) : (
                      <>
                        {run.execution_state === "WaitingHuman" && (
                          <option value="review">从当前检查点继续</option>
                        )}
                        <option value="cancel">取消后续执行</option>
                      </>
                    )}
                  </select>
                </label>
                {mode !== "review" && (
                  <label className="field full">
                    处理依据
                    <textarea
                      name="reason"
                      rows={3}
                      value={reason}
                      required
                      maxLength={2000}
                      disabled={locked}
                      onChange={(event) => setReason(event.target.value)}
                    />
                  </label>
                )}
              </div>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={busy}
                >
                  {busy ? "正在提交" : "确认处理"}
                </button>
              </div>
            </form>
          ) : !canContinue ? (
            <p>当前任务处于终态，没有可继续执行的步骤。</p>
          ) : null}
          <ActionLink href={detail} label="返回任务详情" />
        </Panel>
        <Panel title="恢复规则">
          <p>
            {closed
              ? "原任务的终态和产物保持不变。获准继续时，关联任务只处理尚未完成的目标。"
              : "获准处理人工等待时沿用原任务和检查点。已发生的外部效果需先查询确认。"}
          </p>
          <ActionLink
            href={`#L17?run=${run.run_id}`}
            label="核查未知提交结果"
          />
        </Panel>
      </div>
    </>
  );
}

export default function CancelResumePage({
  api,
  params,
  context,
  navigation,
}: ScreenProps) {
  const run_id = params.get("run") ?? context.object_id;
  const snapshot = useLoad(
    async (signal) => {
      if (!run_id) throw new Error("缺少任务编号");
      return getSnapshot(api, run_id, signal);
    },
    [api, run_id, context.request_epoch],
  );
  const from = params.get("return");
  const requested = from?.startsWith("#/F10?")
    ? new URLSearchParams(from.slice("#/F10?".length))
    : null;
  const project = requested?.get("project");
  const application = requested?.get("application");
  const debugHistory =
    project && application && requested?.get("devrun") === run_id
      ? { project, application }
      : null;
  const detail = !run_id
    ? "#R01"
    : debugHistory
      ? debugHistoryHref(debugHistory, run_id)
      : `#R02?run=${run_id}`;
  return (
    <>
      <PageHead
        title="取消与恢复"
        breadcrumb={navigation?.breadcrumb}
        backHref={detail}
      />
      {navigation?.secondary}
      {snapshot.status === "error" ? (
        <ErrorPanel error={snapshot.error} />
      ) : snapshot.status === "ready" && snapshot.data.run.run_id === run_id ? (
        <RunActionPanel
          key={`${context.request_epoch}:${run_id}`}
          api={api}
          initial={snapshot.data.run}
          detail={detail}
          debugHistory={debugHistory}
        />
      ) : (
        <StatusPanel state="loading" />
      )}
    </>
  );
}

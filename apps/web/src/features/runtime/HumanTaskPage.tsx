import { useEffect, useRef, useState } from "react";
import type { WaitDecision, WaitDecisionResult } from "@senly/contracts/core";
import type { ScreenProps } from "../../app/SenlyApplication";
import { routeHref } from "../../app/routes";
import {
  ActionLink,
  Facts,
  PageHead,
  Panel,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import { decideWait, getSnapshot, getStep, listRunWaits } from "./api";
import type { WaitResult, WaitView } from "./api";
import {
  formatMoment,
  openScreen,
  runFields,
  RunStateStrip,
  useLoad,
} from "./common";

type Operation = "continue" | "reject" | "answer" | "cancel";

function DecisionForm({
  api,
  wait,
  question,
  returnLink,
}: {
  api: ScreenProps["api"];
  wait: WaitView;
  question: NonNullable<WaitResult["question"]>;
  returnLink: { href: string; label: string };
}) {
  const confirmation = question.question_type === "CONFIRM_ACTION";
  const [operation, setOperation] = useState<Operation>(
    confirmation ? "continue" : "answer",
  );
  const [evidence, setEvidence] = useState("");
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [receipt, setReceipt] = useState<WaitDecisionResult | null>(null);
  const pending = useRef(false);
  const key = useRef<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);

  const submit = () => {
    if (pending.current || receipt) return;
    if (operation === "cancel") {
      openScreen("R04", { run: wait.run_id });
      return;
    }
    pending.current = true;
    setBusy(true);
    setError(null);
    const request = new AbortController();
    controller.current = request;
    const execute = async () => {
      const decision: WaitDecision =
        operation === "answer"
          ? { kind: "ANSWER", answer: JSON.parse(answer) as unknown }
          : { kind: operation === "continue" ? "APPROVE" : "REJECT" };
      key.current ??= crypto.randomUUID();
      const saved = await decideWait(
        api,
        wait.wait_id,
        {
          decision,
          parameter_hash: wait.parameter_hash,
          expected_version: wait.version,
          evidence_refs: evidence.trim() ? [evidence.trim()] : [],
        },
        key.current,
        request.signal,
      );
      const current = await listRunWaits(api, wait.run_id, request.signal);
      const resolved = current.items.find(
        (item) => item.wait_id === wait.wait_id,
      );
      if (
        !resolved ||
        resolved.run_id !== wait.run_id ||
        resolved.step_id !== wait.step_id ||
        resolved.decision_ref !== saved.decision_id ||
        resolved.version !== saved.version ||
        resolved.status !== (operation === "reject" ? "Rejected" : "Resolved")
      ) {
        throw new Error("原等待状态与决定回执不一致");
      }
      return saved;
    };
    void execute().then(
      (saved) => {
        if (request.signal.aborted) return;
        setReceipt(saved);
        pending.current = false;
        setBusy(false);
      },
      (failure: unknown) => {
        if (request.signal.aborted) return;
        const inputRejected =
          failure instanceof ApiError &&
          (failure.status === 400 ||
            failure.status === 422 ||
            failure.envelope.recovery_action === "REVISE_INPUT");
        if (inputRejected) {
          key.current = null;
        }
        setError(failure);
        pending.current = false;
        setBusy(false);
      },
    );
  };

  if (receipt)
    return (
      <div role="status">
        <p>人工决定已保存。</p>
        <Facts
          fields={{ 决定回执: receipt.decision_id, 等待版本: receipt.version }}
        />
        <ActionLink {...returnLink} />
      </div>
    );

  const locked = busy || (error !== null && key.current !== null);
  return (
    <>
      {error !== null && <ErrorPanel error={error} />}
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
              value={operation}
              disabled={locked}
              onChange={(event) =>
                setOperation(event.target.value as Operation)
              }
            >
              {confirmation ? (
                <>
                  <option value="continue">从当前检查点继续</option>
                  <option value="reject">拒绝当前请求</option>
                </>
              ) : (
                <option value="answer">补充当前请求</option>
              )}
              <option value="cancel">取消后续执行</option>
            </select>
          </label>
          {operation === "answer" && (
            <label className="field full">
              补充内容 JSON
              <textarea
                name="answer"
                rows={3}
                value={answer}
                disabled={locked}
                required
                onChange={(event) => setAnswer(event.target.value)}
              />
            </label>
          )}
          {operation !== "cancel" && (
            <label className="field full">
              处理依据
              <textarea
                name="reason"
                rows={3}
                value={evidence}
                disabled={locked}
                placeholder="输入已核对资料的引用编号"
                onChange={(event) => setEvidence(event.target.value)}
              />
            </label>
          )}
        </div>
        <div className="form-actions">
          <button type="submit" className="button primary" disabled={busy}>
            {busy ? "正在提交" : "确认处理"}
          </button>
        </div>
      </form>
    </>
  );
}

export default function HumanTaskPage({
  api,
  params,
  context,
  navigation,
}: ScreenProps) {
  const run_id = params.get("run") ?? context.object_id;
  const requested = params.get("wait");
  const data = useLoad(
    async (signal) => {
      if (!run_id) throw new Error("缺少任务编号");
      const [snapshot, waits] = await Promise.all([
        getSnapshot(api, run_id, signal),
        listRunWaits(api, run_id, signal),
      ]);
      const wait = waits.items.find(
        (item) =>
          item.kind === "HUMAN" &&
          (requested ? item.wait_id === requested : item.status === "Pending"),
      );
      if (!wait || wait.status !== "Pending")
        return { run: snapshot.run, requested, wait, question: null };
      const { step } = await getStep(api, run_id, wait.step_id, signal);
      const blocker = step.blockers.find(
        (item) => item.wait_id === wait.wait_id,
      );
      if (
        step.run_id !== run_id ||
        wait.run_id !== run_id ||
        !blocker?.question ||
        blocker.version !== wait.version ||
        blocker.parameter_hash !== wait.parameter_hash
      )
        throw new Error("人工等待版本已变化，请重新读取任务。");
      return { run: snapshot.run, requested, wait, question: blocker.question };
    },
    [api, run_id, requested, context.request_epoch],
  );
  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  if (data.data.run.run_id !== run_id || data.data.requested !== requested)
    return <StatusPanel state="loading" />;

  const { run, wait, question } = data.data;
  const requestedReturn = params.get("return");
  const approvalReturn =
    requestedReturn?.startsWith("#I06?") || requestedReturn?.startsWith("#/I06?")
      ? new URLSearchParams(
          requestedReturn.slice(requestedReturn.indexOf("?") + 1),
        )
      : null;
  const approvalId = approvalReturn?.get("approval");
  const approvalCaseId = approvalReturn?.get("case");
  const history = requestedReturn?.startsWith("#/F10?")
    ? new URLSearchParams(requestedReturn.slice("#/F10?".length))
    : null;
  const project = history?.get("project");
  const application = history?.get("application");
  const runParameter = history?.has("devrun") ? "devrun" : "run";
  const returnLink =
    approvalId && approvalCaseId
      ? {
          href: `#${routeHref(
            "I06",
            new URLSearchParams({
              approval: approvalId,
              case: approvalCaseId,
            }),
          )}`,
          label: "返回审批详情",
        }
      : project && application && history?.get(runParameter) === run.run_id
      ? {
          href: `#${routeHref(
            "F10",
            new URLSearchParams({
              project,
              application,
              [runParameter]: run.run_id,
            }),
          )}`,
          label: "返回运行记录",
        }
      : { href: `#R02?run=${run.run_id}`, label: "返回任务详情" };
  const mayDecide =
    wait?.responsible_principal_id === null ||
    wait?.responsible_principal_id === context.principal_id;
  return (
    <>
      <PageHead
        title="人工处理"
        breadcrumb={navigation?.breadcrumb}
        backHref={returnLink.href}
      />
      {navigation?.secondary}
      <RunStateStrip run={run} />
      <div className="object-line">
        <strong>{run.run_id}</strong>
        <span>{run.manifest_id}</span>
      </div>
      <div className="configuration section-space">
        <Panel title="任务处理">
          <Facts fields={runFields(run)} />
          {wait && (
            <Facts
              fields={{
                当前对象: wait.object_id,
                对象版本: wait.object_version,
                参数版本: wait.parameter_hash,
                责任岗位:
                  wait.responsible_role ??
                  wait.responsible_principal_id ??
                  "未记录",
                处理期限: formatMoment(wait.expires_at),
                当前请求: wait.question ?? "未记录",
                处理用途: wait.purpose,
                ...(wait.decision_ref ? { 决定回执: wait.decision_ref } : {}),
              }}
            />
          )}
          {wait &&
          question &&
          mayDecide &&
          Date.parse(wait.expires_at) > Date.now() ? (
            <DecisionForm
              key={`${context.request_epoch}:${wait.wait_id}:${wait.version}`}
              api={api}
              wait={wait}
              question={question}
              returnLink={returnLink}
            />
          ) : (
            <>
              <p>
                {!wait || wait.status !== "Pending"
                  ? "当前任务没有需要提交的人工决定。"
                  : !mayDecide
                    ? "当前员工没有该项人工决定的处理资格。"
                    : "当前等待已超过处理期限。"}
              </p>
              <ActionLink {...returnLink} />
            </>
          )}
        </Panel>
        <Panel title="恢复规则">
          <p>
            恢复等待中的任务会沿用原 Run
            和检查点。已发生的外部效果需先查询确认。
          </p>
          <ActionLink
            href={`#L17?run=${run.run_id}`}
            label="核查未知提交结果"
          />
          <ActionLink href={`#R04?run=${run.run_id}`} label="取消与恢复" />
        </Panel>
      </div>
    </>
  );
}

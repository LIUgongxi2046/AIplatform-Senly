import type { SchemaDebugReport } from "@senly/contracts/runtime";
import { checkStatus, getSnapshot, listArtifacts, listRunWaits, listSteps, readResult } from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import { checked, runtimeValidator } from "../../lib/schema";
import {
  ActionLink,
  Facts,
  PageHead,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { formatMoment, runFields, stateLabel, useLoad } from "./common";
import { RunArtifactsPanel } from "./RunArtifactsPanel";

const reportSchema = "urn:senly:lld:runtime:1.0.0#/$defs/SchemaDebugReport";
const publishedQueue = "application-workflow";

function PublishedWorkflowResult({ api, context, runId, results, succeeded }: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  runId: string;
  results: string[];
  succeeded: boolean;
}) {
  const final = useLoad(
    async (signal) => {
      if (!succeeded) return null;
      const artifacts = await listArtifacts(api, runId, signal);
      const report = artifacts.items.find((item) =>
        item.schema_id === reportSchema && results.includes(item.result_ref),
      );
      if (!report) throw new Error("当前已完成任务缺少原结果回执");
      const result = await readResult(api, report.result_ref, signal);
      if (result.result_ref !== report.result_ref || result.schema_id !== report.schema_id ||
        result.schema_version !== report.schema_version)
        throw new Error("产物正文与原引用或类型版本不一致");
      const content = checked(runtimeValidator<SchemaDebugReport>("SchemaDebugReport"), result.content);
      if (!content.passed || content.workflow?.output == null)
        throw new Error("原工作流缺少已确认的输出");
      return { reference: result.result_ref, output: content.workflow.output };
    },
    [api, context.request_epoch, runId, succeeded, results.join(",")],
  );
  return (
    <Panel title="关联成果">
      {!succeeded && <p>当前任务尚未生成最终结果。</p>}
      {succeeded && final.status === "loading" && <StatusPanel state="loading" />}
      {final.status === "error" && <ErrorPanel error={final.error} />}
      {succeeded && final.status === "ready" && final.data && (
        <section aria-label="最终结果">
          <h3>最终结果</h3>
          <p className="caption">结果引用 {final.data.reference}</p>
          <pre>{JSON.stringify(final.data.output, null, 2)}</pre>
        </section>
      )}
    </Panel>
  );
}

export default function RunDetailPage({
  api,
  params,
  context,
  workbench,
  navigation,
  verifyStatus = false,
}: ScreenProps & { verifyStatus?: boolean }) {
  const run_id = params.get("run") ?? context.object_id;
  const data = useLoad(
    async (signal) => {
      if (!run_id) return null;
      const snapshot = await (verifyStatus
        ? checkStatus(api, run_id, signal)
        : getSnapshot(api, run_id, signal));
      const [steps, waits] = await Promise.all([
        listSteps(api, run_id, signal), listRunWaits(api, run_id, signal),
      ]);
      return [snapshot, steps, waits] as const;
    },
    [api, context.request_epoch, run_id, verifyStatus],
    (current) => {
      return !verifyStatus && current?.[1].items.some((step) => step.queue === publishedQueue) &&
        ["Created", "Running", "WaitingHuman"].includes(current[0].run.execution_state)
        ? 750 : false;
    },
  );
  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  if (data.data === null || run_id === null)
    return <ErrorPanel error={new Error("缺少任务编号")} />;
  const [snapshot, steps, waits] = data.data;
  const run = snapshot.run;
  const check = "checks" in snapshot ? snapshot : null;
  if (run.run_id !== run_id) throw new Error("核查结果与当前任务不一致");
  const pendingHuman = waits.items.find(
    (item) => item.kind === "HUMAN" && item.status === "Pending",
  );
  const originalWrite = waits.items.find(
    (item) => item.kind === "UNKNOWN_WRITE",
  );
  const target = (screen_id: string) =>
    `#${screen_id}?run=${encodeURIComponent(run_id)}`;
  const publishedSteps = steps.items.filter((step) => step.queue === publishedQueue);
  const results = publishedSteps.flatMap((step) => step.result_ref ? [step.result_ref] : []);
  const process = new URLSearchParams({ run: run_id });
  if (pendingHuman) process.set("wait", pendingHuman.wait_id);
  const metering = {
    NotApplicable: "不适用",
    Pending: "等待回执",
    Unknown: "待核对",
    Reconciled: "已核对",
  }[run.metering_state];
  const audit = { Pending: "待归档", Complete: "完整", Gap: "存在缺口" }[
    run.audit_state
  ];
  const business =
    run.business_state.state ??
    (run.business_state.authority === "NOT_APPLICABLE"
      ? "不适用"
      : "尚未取得业务状态");
  return (
    <>
      <PageHead
        title={verifyStatus ? "任务状态核查" : "任务详情"}
        breadcrumb={navigation?.breadcrumb}
        backHref={workbench === "employee" ? "#W01" : "#R01"}
        actions={
          <>
            {verifyStatus && (
              <ActionLink href={target("R02")} label="返回任务详情" />
            )}
            <ActionLink
              href={pendingHuman ? `#R03?${process}` : target("R04")}
              label="处理任务"
            />
            {originalWrite && (
              <ActionLink href={target("L17")} label="核查原请求回执" />
            )}
          </>
        }
      />
      {navigation?.secondary}
      <div className="state-strip" aria-label="任务四项状态">
        <Pill value={`执行：${stateLabel(run.execution_state)}`} />
        <Pill value={`业务：${business}`} />
        <Pill value={`计量：${metering}`} />
        <Pill value={`审计：${audit}`} />
        <ActionLink href={target("R08")} label="核查状态" kind="text-button" />
      </div>
      <div className="object-line">
        <strong>{run.run_id}</strong>
        <span>发布清单 {run.manifest_id}</span>
        {run.resumed_from_run_id && (
          <span>继续自 {run.resumed_from_run_id}</span>
        )}
      </div>
      <div className="grid-two section-space">
        <Panel title={verifyStatus ? "四项状态依据" : "任务信息"}>
          <Facts
            fields={[
              ...runFields(run),
              ...(check?.checks.map((item) => ({
                name: `${item.name}依据`,
                value: item.evidence_ref
                  ? `${item.detail} · ${item.evidence_ref}`
                  : item.detail,
              })) ?? []),
              ...(check
                ? [
                    {
                      name: "核查时点",
                      value: formatMoment(check.checked_at),
                    },
                  ]
                : []),
              {
                name: "责任岗位",
                value: pendingHuman?.responsible_role ?? "尚未提供",
              },
              {
                name: "等待原因",
                value: pendingHuman?.question ?? "当前没有人工等待",
              },
            ]}
          />
          <p className="caption">
            业务接收、费用回执和审计证据分别确认，不随模型执行自动完成。
          </p>
        </Panel>
        {publishedSteps.length ? (
          <PublishedWorkflowResult
            key={run_id}
            api={api}
            context={context}
            runId={run_id}
            results={results}
            succeeded={run.execution_state === "Succeeded"}
          />
        ) : <RunArtifactsPanel key={run_id} api={api} context={context} runId={run_id} />}
      </div>
      <div className="grid-two section-space">
        <Panel title="处理进度">
          {steps.items.length === 0 ? (
            <div className="empty">
              <p>当前记录暂无处理事件。</p>
            </div>
          ) : (
            <ol className="timeline">
              {steps.items
                .slice()
                .reverse()
                .map((step, index) => (
                  <li key={step.step_id}>
                    <span className="timeline-dot">
                      {steps.items.length - index}
                    </span>
                    <div>
                      <div className="timeline-title">
                        <strong>{step.node_key}</strong>
                        <time>{formatMoment(step.occurred_at)}</time>
                      </div>
                      <p>{stateLabel(step.status)}</p>
                      <small className="caption">{step.step_id}</small>
                    </div>
                  </li>
                ))}
            </ol>
          )}
        </Panel>
        <Panel title="关联记录">
          <ActionLink href={target("R05")} label="查看调用与 Trace" />
          <ActionLink href={target("R07")} label="查看审计证据" />
          <ActionLink href={target("W05")} label="转交当前任务" />
          <ActionLink href={target("L10")} label="核对业务结果" />
        </Panel>
      </div>
    </>
  );
}

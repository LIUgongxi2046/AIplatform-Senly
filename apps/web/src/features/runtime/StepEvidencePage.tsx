import type { ModelCallView } from "@senly/contracts/metering";
import type { StepEvidenceView } from "@senly/contracts/runtime";
import { parseRoute, routeHref } from "../../app/routes";
import { organizationName } from "../../app/context";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ErrorPanel } from "../../components/States";
import { StepOutputContent } from "./ArtifactPreview";
import {
  ActionLink,
  Facts,
  Icon,
  PageHead,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { readCall } from "../model_gateway/api";
import { getStepEvidence, readStepOutput } from "./api";
import {
  formatMoment,
  RunStateStrip,
  stateLabel,
  statusClass,
  useLoad,
} from "./common";

function relatedHref(screen: string, params: Record<string, string>) {
  return `#${routeHref(screen, new URLSearchParams(params))}`;
}

function sourceHref(
  requested: string | null,
  run: string,
  step: string,
  span: string | null,
) {
  if (requested && /^#\/?R0[59]\?/.test(requested)) {
    const route = parseRoute(requested);
    const sourceRun = route.params.get("devrun") ?? route.params.get("run");
    if (
      ["R05", "R09"].includes(route.screen_id) &&
      sourceRun === run &&
      route.params.get("step") === step
    ) {
      return `#${routeHref(route.screen_id, route.params)}`;
    }
  }
  return relatedHref("R05", { run, step, ...(span === null ? {} : { span }) });
}

function elapsed(started: string | null, finished: string | null) {
  return started !== null && finished !== null
    ? `${Date.parse(finished) - Date.parse(started)} ms`
    : "未记录";
}

function formatCallUsage(call: ModelCallView) {
  if (!call.native_usage.length) {
    return call.usage_state === "Unknown" ? "供应商未返回，待核对" : "未记录";
  }
  return call.native_usage
    .map(
      (entry) =>
        `${entry.source_field}: ${entry.quantity ?? "未知"} ${entry.native_unit} (${entry.state})`,
    )
    .join(" / ");
}

function SpanUsageFacts({
  api,
  runId,
  stepId,
  callId,
}: {
  api: ScreenProps["api"];
  runId: string;
  stepId: string;
  callId: string;
}) {
  const callData = useLoad(
    async (signal) => {
      const call = await readCall(api, callId, signal);
      if (call.call_id !== callId || call.run_id !== runId || call.step_id !== stepId)
        throw new Error("模型计量记录与当前执行步骤不一致");
      return call;
    },
    [api, callId, runId, stepId],
  );
  if (callData.status === "loading") {
    return <StatusPanel state="loading" title="正在读取模型计量明细" />;
  }
  if (callData.status === "error") {
    return <ErrorPanel error={callData.error} onRead={callData.reload} />;
  }
  const record = callData.data;
  return (
    <Facts
      fields={{
        模型版本: `${record.configuration.provider} · ${record.configuration.model_version}`,
        计量状态: `${record.send_state} / ${record.usage_state}`,
        请求回执: record.provider_request_id ?? "未记录",
        原生用量: formatCallUsage(record),
        确认费用:
          record.actual_amount === null
            ? "待核对"
            : `${record.actual_amount} ${record.currency}`,
      }}
    />
  );
}

function OriginalDocuments({
  api,
  step,
}: {
  api: ScreenProps["api"];
  step: StepEvidenceView["step"];
}) {
  const data = useLoad(
    async (signal) => {
      if (step.result_ref === null) return null;
      const output = await readStepOutput(
        api,
        step.run_id,
        step.step_id,
        step.result_ref,
        signal,
      );
      if (
        output.run_id !== step.run_id ||
        output.step_id !== step.step_id ||
        output.result_ref !== step.result_ref
      ) {
        throw new Error("步骤正文与原引用不一致");
      }
      return output;
    },
    [api, step],
  );
  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} onRead={data.reload} />;
  return (
    <>
      <details className="obs-code" open>
        <summary>输入</summary>
        {data.data?.input_available ? (
          <pre>{JSON.stringify(data.data.input, null, 2)}</pre>
        ) : (
          <p>没有单独保存的节点输入。</p>
        )}
      </details>
      <details className="obs-code" open={step.status === "Failed"}>
        <summary>输出与回执</summary>
        {data.data ? (
          <StepOutputContent result={data.data} />
        ) : (
          <p>当前步骤尚无原输出。</p>
        )}
      </details>
    </>
  );
}

export default function StepEvidencePage(props: ScreenProps) {
  const run = props.params.get("run") ?? props.context.object_id;
  const step = props.params.get("step");
  const span = props.params.get("span");
  return (
    <StepEvidenceSelection
      key={`${props.context.request_epoch}:${run}:${step}:${span}`}
      {...props}
    />
  );
}

function StepEvidenceSelection({
  api,
  context,
  params,
  navigation,
}: ScreenProps) {
  const runId = params.get("run") ?? context.object_id;
  const stepId = params.get("step");
  const spanId = params.get("span");
  const data = useLoad(
    async (signal) => {
      if (runId === null || (stepId === null && spanId === null))
        throw new Error("缺少运行、步骤或 Span 编号");
      const view = await getStepEvidence(api, runId, stepId, spanId, signal);
      if (
        view.run.run_id !== runId ||
        view.run.environment_id !== context.environment_id ||
        view.run.organization_id !== context.organization_id ||
        view.step.run_id !== runId ||
        (stepId !== null && stepId !== view.step.step_id) ||
        (spanId !== null &&
          (view.span?.span_id !== spanId ||
            view.span.run_id !== runId ||
            view.span.step_id !== view.step.step_id))
      )
        throw new Error("节点证据与当前运行或范围不一致");
      return view;
    },
    [
      api,
      runId,
      stepId,
      spanId,
      context.environment_id,
      context.organization_id,
    ],
  );
  const evidence = data.status === "ready" ? data.data : null;
  const back =
    runId === null
      ? "#/R01"
      : sourceHref(
          params.get("return"),
          runId,
          evidence?.step.step_id ?? stepId ?? "",
          spanId,
        );

  return (
    <>
      <PageHead
        title="节点详情"
        breadcrumb={navigation?.breadcrumb}
        backHref={back}
        actions={<ActionLink href={back} label="返回完整链路" kind="button" />}
      />
      {navigation?.secondary}
      {data.status === "loading" && <StatusPanel state="loading" />}
      {data.status === "error" && <ErrorPanel error={data.error} onRead={data.reload} />}
      {evidence && (
        <EvidencePanels
          organization={organizationName(context)}
          api={api}
          evidence={evidence}
          back={back}
          source={params}
        />
      )}
    </>
  );
}

function EvidencePanels({
  organization,
  api,
  evidence,
  back,
  source,
}: {
  api: ScreenProps["api"];
  organization: string;
  evidence: StepEvidenceView;
  back: string;
  source: URLSearchParams;
}) {
  const { run, step, span, attempts, waits } = evidence;
  const scope = { run: run.run_id };
  const selected = {
    ...scope,
    step: step.step_id,
    ...(span ? { span: span.span_id } : {}),
  };
  const returnParams = new URLSearchParams(source);
  for (const [key, value] of Object.entries(selected))
    returnParams.set(key, value);
  const audit = relatedHref("R07", {
    ...selected,
    return: `#${routeHref("R06", returnParams)}`,
  });
  const humanTasks = waits.filter(
    (wait) => wait.kind === "HUMAN" && wait.status === "Pending",
  );
  const unknownWrites = waits.filter(
    (wait) => wait.kind === "UNKNOWN_WRITE" && wait.status === "Pending",
  );
  return (
    <>
      <section className="panel panel-pad obs-trace-head">
        <div>
          <span className="caption">{run.manifest_id}</span>
          <h2>{step.node_key}</h2>
          <p>
            {run.run_id} · {organization}
          </p>
        </div>
        <div>
          <Pill value={statusClass(run.execution_state)} />
          <p className="caption">{formatMoment(run.created_at)}</p>
        </div>
      </section>
      <RunStateStrip run={run} />
      <div className="obs-node-detail section-space">
        <section className="panel panel-pad">
          <div className="obs-node-heading">
            <span className="obs-kind">
              <Icon name={span ? "layers" : "workflow"} />
              {span ? "模型" : "执行步骤"}
            </span>
            <Pill value={statusClass(step.status)} />
          </div>
          <h2>{step.node_key}</h2>
          <p className="caption">
            {step.queue} · {span?.span_id ?? step.step_id}
          </p>
          {step.error && (
            <div className="obs-node-error">
              <strong>{step.error.code}</strong>
              <p>{step.error.message}</p>
            </div>
          )}
          <Facts
            fields={{
              节点耗时: elapsed(step.started_at, step.finished_at),
              开始时间: formatMoment(step.started_at),
              结束时间: formatMoment(step.finished_at),
              前置节点: step.dependencies.join("、") || "无",
            }}
          />
          <OriginalDocuments
            key={`${step.step_id}:${step.result_ref}`}
            api={api}
            step={step}
          />
          <div className="form-actions">
            <ActionLink href={back} label="返回完整链路" kind="button" />
            {humanTasks.map((item) => (
              <ActionLink
                key={item.wait_id}
                href={relatedHref("R03", { ...scope, wait: item.wait_id })}
                label="处理人工任务"
                kind="button"
              />
            ))}
            {unknownWrites.map((item) => (
              <ActionLink
                key={item.wait_id}
                href={relatedHref("L17", { ...scope, wait: item.wait_id })}
                label="查询原请求"
                kind="button"
              />
            ))}
          </div>
        </section>
        <aside>
          <Panel title="执行尝试">
            {attempts.length > 0 ? (
              <ol className="obs-attempts">
                {attempts.map((attempt) => (
                  <li key={`${attempt.job_id}:${attempt.attempt_no}`}>
                    <strong>第 {attempt.attempt_no} 次</strong>
                    <span>{stateLabel(attempt.status)}</span>
                    <small>
                      {elapsed(attempt.started_at, attempt.finished_at)}
                      {attempt.error_ref && ` · ${attempt.error_ref}`}
                    </small>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="caption">当前步骤未记录独立执行尝试。</p>
            )}
          </Panel>
          <Panel title="关联记录">
            <Facts
              fields={{
                Trace: span?.trace_id ?? "未记录",
                Run: run.run_id,
                Step: step.step_id,
                节点版本: step.version,
              }}
            />
            <ActionLink href={audit} label="审计证据" kind="button" />
          </Panel>
          {span && (
            <Panel title="计量回执">
              <div className="obs-call">
                <strong>{span.call_id}</strong>
                <SpanUsageFacts
                  api={api}
                  runId={run.run_id}
                  stepId={step.step_id}
                  callId={span.call_id}
                />
                <ActionLink
                  href={relatedHref("U04", { call: span.call_id })}
                  label="查看调用费用"
                  kind="button"
                />
              </div>
            </Panel>
          )}
        </aside>
      </div>
    </>
  );
}

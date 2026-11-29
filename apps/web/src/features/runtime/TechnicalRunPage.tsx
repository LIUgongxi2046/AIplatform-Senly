import type { ModelCallView } from "@senly/contracts/metering";
import {
  getTechnical,
  listStepSpans,
  readStepOutput,
  type TechnicalView,
} from "./api";
import { listCalls } from "../model_gateway/api";
import { scopeAllows } from "../catalog/api";
import type { ScreenProps } from "../../app/SenlyApplication";
import { parseRoute, routeHref } from "../../app/routes";
import {
  ActionLink,
  Facts,
  PageHead,
  Panel,
  Pill,
  SectionNav,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { ArtifactPreview, StepOutputContent } from "./ArtifactPreview";
import { StepEvidenceLinks } from "./StepEvidenceLinks";
import { formatMoment, statusClass, useLoad } from "./common";
import { screenDefinition } from "./screens-data";

function summarizeUsage(calls: ModelCallView[]) {
  let promptTokens = 0;
  let completionTokens = 0;
  let totalTokens = 0;
  let knownPrompt = false;
  let knownCompletion = false;
  let knownTotal = false;
  for (const call of calls) {
    for (const entry of call.native_usage) {
      const qty = entry.quantity !== null ? Number(entry.quantity) : NaN;
      if (entry.state !== "Known" || !Number.isFinite(qty)) continue;
      if (
        entry.source_field === "prompt_tokens" ||
        entry.category === "INPUT"
      ) {
        promptTokens += qty;
        knownPrompt = true;
      } else if (
        entry.source_field === "completion_tokens" ||
        entry.category === "OUTPUT"
      ) {
        completionTokens += qty;
        knownCompletion = true;
      } else if (entry.category === "TOTAL") {
        totalTokens += qty;
        knownTotal = true;
      }
    }
  }
  if (!knownTotal && (knownPrompt || knownCompletion)) {
    totalTokens = promptTokens + completionTokens;
    knownTotal = true;
  }
  return {
    promptTokens,
    completionTokens,
    totalTokens,
    hasKnown: knownPrompt || knownCompletion || knownTotal,
  };
}

function StepEvidence({
  api,
  node,
  results,
}: {
  api: ScreenProps["api"];
  node: TechnicalView["steps"][number];
  results: TechnicalView["results"];
}) {
  const stored = useLoad(
    async (signal) => {
      if (node.result_ref === null) return null;
      const ref = results.find((item) => item.result_ref === node.result_ref);
      if (
        !ref ||
        ref.run_id !== node.run_id ||
        !(ref.resource_type === "message" ||
          (ref.resource_type === "step_output" && ref.object_id === node.step_id))
      ) {
        throw new Error("原结果与当前运行或步骤不一致");
      }
      const body = await readStepOutput(
        api,
        node.run_id,
        node.step_id,
        ref.result_ref,
        signal,
      );
      if (
        body.run_id !== node.run_id ||
        body.step_id !== node.step_id ||
        body.result_ref !== ref.result_ref ||
        body.schema_id !== ref.schema_id ||
        body.schema_version !== ref.schema_version
      ) {
        throw new Error("步骤正文与原引用或格式版本不一致");
      }
      return body;
    },
    [api, node, results],
  );
  return (
    <Panel title={`节点证据 · ${node.node_key}`}>
      {stored.status === "loading" && <StatusPanel state="loading" />}
      {stored.status === "error" && <ErrorPanel error={stored.error} onRead={stored.reload} />}
      {stored.status === "ready" && (
        <div className="grid-two">
          <div>
            <h3>输入</h3>
            {stored.data?.input_available ? (
              <pre>{JSON.stringify(stored.data.input, null, 2)}</pre>
            ) : (
              <p>没有单独保存的节点输入。</p>
            )}
          </div>
          <div>
            <h3>输出</h3>
            {stored.data ? (
              <StepOutputContent result={stored.data} />
            ) : (
              <p>当前步骤尚无原输出。</p>
            )}
          </div>
        </div>
      )}
      {node.error && <div className="dev7-alert">{node.error.message}</div>}
    </Panel>
  );
}

export default function TechnicalRunPage({
  api,
  params,
  context,
  navigation,
}: ScreenProps) {
  const screen = screenDefinition("R09");
  const debugRun = params.get("devrun");
  const serviceRun = params.get("run");
  const run_id = debugRun ?? serviceRun ?? context.object_id;
  const project = params.get("project");
  const selected = params.get("node");
  const selectedStep = params.get("step");
  const resultRef = params.get("result");
  const requestedReturn = params.get("return");
  const listReturn =
    requestedReturn && /^#\/?R01(?:\?|$)/.test(requestedReturn)
      ? `#${routeHref("R01", parseRoute(requestedReturn).params)}`
      : null;
  const kind = debugRun ? "debug" : listReturn ? "service" : null;
  const data = useLoad(
    async (signal) => {
      if (!run_id) throw new Error("缺少运行编号");
      if (debugRun !== null && serviceRun !== null)
        throw new Error("技术运行地址同时指定了两条来源");
      const [view, spans] = await Promise.all([
        getTechnical(api, run_id, signal, { project_id: project, kind }),
        listStepSpans(api, run_id, signal),
      ]);
      if (
        view.run.environment_id !== context.environment_id ||
        view.run.organization_id !== context.organization_id ||
        (project !== null && view.admission.project_id !== project) ||
        (kind !== null &&
          kind !== (view.admission.schema_debug ? "debug" : "service"))
      ) {
        throw new Error("技术运行详情与当前范围不一致");
      }
      if (
        spans.items.some(
          (item) =>
            item.run_id !== run_id ||
            !view.steps.some((step) => step.step_id === item.step_id),
        )
      ) {
        throw new Error("调用 Span 与当前运行不一致");
      }
      return { view, spans: spans.items };
    },
    [api, run_id, debugRun, serviceRun, project, kind, context.request_epoch],
  );
  const hasSpans = data.status === "ready" && data.data.spans.length > 0;
  const usageData = useLoad(async signal => {
    if (!hasSpans || !run_id) return [];
    const session = await api.session(signal);
    if (!scopeAllows(session, context, context.organization_id, "usage.read")) return null;
    return (await listCalls(api, signal, {run_id})).items;
  }, [api, context.request_epoch, run_id, hasSpans]);
  const returnParams = requestedReturn?.startsWith("#/D11?")
    ? new URLSearchParams(requestedReturn.slice("#/D11?".length))
    : null;
  const back =
    resultRef !== null &&
    returnParams !== null &&
    returnParams.get("run") === run_id &&
    returnParams.get("result") === resultRef
      ? {
          id: "D11",
          label: "文件与产物",
          href: `#${routeHref("D11", returnParams)}`,
        }
      : { id: "R01", label: "运行记录", href: listReturn ?? "#/R01" };

  if (data.status !== "ready")
    return (
      <>
        <PageHead
          title={screen.title}
          breadcrumb={navigation?.breadcrumb}
          back={back}
        />
        {navigation?.secondary}
        {data.status === "loading" ? (
          <StatusPanel state="loading" />
        ) : (
          <ErrorPanel error={data.error} onRead={data.reload} />
        )}
      </>
    );
  const { view, spans } = data.data;
  const calls = usageData.status === "ready" ? usageData.data ?? [] : [];
  const usage = summarizeUsage(calls);
  const inspected = view.steps.filter(
    (item) =>
      (selectedStep === null || item.step_id === selectedStep) &&
      (selected === null || item.node_key === selected),
  );
  const explicitStep = selectedStep !== null || selected !== null;
  const node = explicitStep
    ? inspected.length === 1
      ? inspected[0]
      : undefined
    : (view.steps.find((item) => item.error !== null) ?? view.steps[0]);
  const result = view.results.find((item) => item.result_ref === resultRef);
  const debug =
    typeof view.admission.schema_debug === "object" &&
    view.admission.schema_debug !== null;
  const admitted = debug
    ? view.admission.schema_debug
    : view.admission.published_workflow;
  const draftRevision =
    typeof admitted === "object" &&
    admitted !== null &&
    "application_revision" in admitted &&
    typeof admitted.application_revision === "string"
      ? admitted.application_revision
      : null;
  const source = debug ? "项目调试" : "线上运行";
  const version =
    debug && draftRevision ? `草稿 r${draftRevision}` : view.run.manifest_id;
  const serviceLink = (page: string) =>
    `#${routeHref(page, new URLSearchParams({ run: view.run.run_id }))}`;
  const debugLink = new URLSearchParams({
    devrun: view.run.run_id,
    application: view.application_id,
  });
  if (typeof view.admission.project_id === "string")
    debugLink.set("project", view.admission.project_id);
  const title =
    typeof view.input === "object" &&
    view.input !== null &&
    "text" in view.input &&
    typeof view.input.text === "string" &&
    view.input.text.trim()
      ? view.input.text
      : view.run.run_id;

  return (
    <div className="dev7">
      <PageHead
        title={screen.title}
        breadcrumb={navigation?.breadcrumb}
        back={back.id === "D11" ? back : undefined}
        backHref={back.id === "R01" ? back.href : undefined}
        actions={
          <>
            {back.id === "R01" && (
              <ActionLink href={back.href} label="返回运行记录" kind="button" />
            )}
            {debug ? (
              <a className="button" href={`#${routeHref("D03", debugLink)}`}>
                在项目中查看调试
              </a>
            ) : (
              <ActionLink
                href={serviceLink("R05")}
                label="完整服务链路"
                kind="button"
              />
            )}
          </>
        }
      />
      {navigation?.secondary ?? (
        <SectionNav items={screen.sections} currentId="R09" />
      )}
      <div className="dev7-run-banner">
        <div>
          <code>{view.run.run_id}</code>
          <h2>{title}</h2>
          <p>
            {source} · {view.run.environment_id} · {version}
          </p>
        </div>
        <Pill value={statusClass(view.run.execution_state)} />
      </div>
      {resultRef !== null && (
        <Panel title="原运行输入与产物">
          {result ? (
            <div className="grid-two">
              <div>
                <h3>输入</h3>
                <pre>{JSON.stringify(view.input, null, 2)}</pre>
              </div>
              <div>
                <h3>产物</h3>
                <ArtifactPreview
                  key={result.result_ref}
                  api={api}
                  artifact={result}
                />
              </div>
            </div>
          ) : (
            <ErrorPanel error={new Error("所选产物不属于当前运行")} />
          )}
        </Panel>
      )}
      <div className="grid-two">
        <Panel title="运行快照">
          <Facts
            fields={[
              { name: "来源", value: source },
              { name: "发起人", value: view.run.initiator_id },
              { name: "环境", value: view.run.environment_id },
              { name: "版本", value: version },
              {
                name: "项目",
                value:
                  typeof view.admission.project_id === "string"
                    ? view.admission.project_id
                    : "未登记",
              },
              { name: "运行状态", value: view.run.execution_state },
              {
                name: "业务状态",
                value: view.run.business_state.state ?? "未登记",
              },
              { name: "计量状态", value: view.run.metering_state },
              { name: "审计状态", value: view.run.audit_state },
              { name: "开始时间", value: formatMoment(view.run.created_at) },
              { name: "处理期限", value: formatMoment(view.run.deadline_at) },
            ]}
          />
        </Panel>
        <Panel title="结果与计量">
          {usageData.status === "error" && <ErrorPanel error={usageData.error} onRead={usageData.reload} />}
          <Facts
            fields={[
              { name: "节点数量", value: String(view.steps.length) },
              { name: "结果数量", value: String(view.results.length) },
              { name: "等待数量", value: String(view.waits.length) },
              { name: "事件数量", value: String(view.events.length) },
              { name: "模型调用", value: usageData.status !== "ready" ? "—" : usageData.data === null ? "无用量查看权限" : String(calls.length) },
              {
                name: "Token 消耗",
                value: calls.length
                  ? usage.hasKnown
                    ? `输入 ${usage.promptTokens} / 输出 ${usage.completionTokens} / 合计 ${usage.totalTokens}`
                    : "待核对"
                  : "—",
              },
              { name: "输入快照", value: "已固定" },
              {
                name: "业务接收",
                value: view.run.business_state.state ?? "未登记",
              },
            ]}
          />
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="执行节点">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {[
                    "节点 / Span",
                    "类型",
                    "执行状态",
                    "耗时",
                    "错误 / 回执",
                    "操作",
                  ].map((label) => (
                    <th key={label} scope="col">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {view.steps.map((step) => {
                  const next = new URLSearchParams(params);
                  next.delete("node");
                  next.set("step", step.step_id);
                  return (
                    <tr key={step.step_id}>
                      <td>
                        {step.node_key}
                        <small>{step.step_id}</small>
                      </td>
                      <td>{step.queue}</td>
                      <td>
                        <Pill value={statusClass(step.status)} />
                      </td>
                      <td>
                        {step.started_at && step.finished_at
                          ? `${new Date(step.finished_at).getTime() - new Date(step.started_at).getTime()} ms`
                          : "—"}
                      </td>
                      <td>{step.error?.message ?? step.result_ref ?? "—"}</td>
                      <td>
                        <a
                          className="text-button"
                          href={`#${routeHref("R09", next)}`}
                        >
                          查看输入输出
                        </a>
                        <StepEvidenceLinks
                          run={view.run.run_id}
                          step={step.step_id}
                          spans={spans}
                          source={`#${routeHref("R09", next)}`}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
      {calls.length > 0 && (
        <div className="section-space">
          <Panel title="模型调用与 Token 消耗">
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    {[
                      "调用编号",
                      "模型 / 供应商",
                      "状态",
                      "原生 Token 明细",
                      "确认费用",
                      "操作",
                    ].map((label) => (
                      <th key={label} scope="col">
                        {label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {calls.map((call) => (
                    <tr key={call.call_id}>
                      <td>
                        <code>{call.call_id}</code>
                        <small>{call.provider_request_id ?? "未记录回执"}</small>
                      </td>
                      <td>
                        {call.configuration.provider} ·{" "}
                        {call.configuration.model_version}
                      </td>
                      <td>
                        <Pill value={call.usage_state} />
                        <small>{call.send_state}</small>
                      </td>
                      <td>
                        {call.native_usage.length
                          ? call.native_usage
                              .map(
                                (entry) =>
                                  `${entry.source_field}: ${entry.quantity ?? "未知"} ${entry.native_unit}`,
                              )
                              .join(" / ")
                          : call.usage_state === "Unknown"
                            ? "待核对"
                            : "—"}
                      </td>
                      <td>
                        {call.actual_amount === null
                          ? "待核对"
                          : `${call.actual_amount} ${call.currency}`}
                      </td>
                      <td>
                        <a
                          className="text-button"
                          href={`#${routeHref("U04", new URLSearchParams({ call: call.call_id }))}`}
                        >
                          查看调用费用（U04）
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      )}
      {explicitStep && !node && (
        <ErrorPanel error={new Error("当前运行没有唯一匹配的步骤")} />
      )}
      {node && (
        <div className="section-space">
          <StepEvidence
            key={`${node.step_id}:${node.result_ref}`}
            api={api}
            node={node}
            results={view.results}
          />
        </div>
      )}
      {!debug && (
        <Panel title="关联原始记录">
          <div className="form-actions">
            <ActionLink
              href={serviceLink("R05")}
              label="执行链路"
              kind="button"
            />
            <ActionLink
              href={serviceLink("R07")}
              label="受控执行证据"
              kind="button"
            />
            <ActionLink
              href={serviceLink("R02")}
              label="业务任务详情"
              kind="button"
            />
          </div>
        </Panel>
      )}
      <div className="section-space">
        <Panel title="运行事件">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {["时间", "事件", "说明"].map((label) => (
                    <th key={label} scope="col">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {view.events.map((event) => (
                  <tr key={event.event_id}>
                    <td>{formatMoment(event.occurred_at)}</td>
                    <td>{event.event_type}</td>
                    <td>{event.event_id}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
    </div>
  );
}

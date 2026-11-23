import { useState } from "react";
import { getTechnical } from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import { routeHref } from "../../app/routes";
import {
  ActionLink,
  Facts,
  PageHead,
  Panel,
  RecordTable,
  SectionNav,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { ArtifactPreview } from "./ArtifactPreview";
import { formatMoment, useLoad } from "./common";
import { screenDefinition } from "./screens-data";

export default function TechnicalRunPage({
  api,
  params,
  context,
  navigation,
}: ScreenProps) {
  const screen = screenDefinition("R09");
  const run_id = params.get("run") ?? context.object_id;
  const resultRef = params.get("result");
  const [selected, setSelected] = useState(params.get("node") ?? "");
  const data = useLoad(
    async (signal) => {
      if (!run_id) throw new Error("缺少运行编号");
      const view = await getTechnical(api, run_id, signal);
      if (
        view.run.environment_id !== context.environment_id ||
        view.run.organization_id !== context.organization_id
      ) {
        throw new Error("技术运行详情与当前范围不一致");
      }
      return view;
    },
    [api, run_id, context.environment_id, context.organization_id],
  );
  const requestedReturn = params.get("return");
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
      : { id: "R01", label: "运行记录", href: "#R01" };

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
          <ErrorPanel error={data.error} />
        )}
      </>
    );
  const view = data.data;
  const node =
    view.steps.find((item) => item.node_key === selected) ?? view.steps[0];
  const result = view.results.find((item) => item.result_ref === resultRef);

  return (
    <>
      <PageHead
        title={screen.title}
        breadcrumb={navigation?.breadcrumb}
        back={back}
        actions={
          <>
            <ActionLink
              href={`#R05?run=${encodeURIComponent(view.run.run_id)}`}
              label="执行链路"
              kind="button"
            />
            <ActionLink
              href={`#R02?run=${encodeURIComponent(view.run.run_id)}`}
              label="业务任务详情"
              kind="button"
            />
          </>
        }
      />
      {navigation?.secondary ?? (
        <SectionNav items={screen.sections} currentId="R09" />
      )}
      <div className="dev7-run-banner">
        <div>
          <code>{view.run.run_id}</code>
          <h2>{view.run.manifest_id}</h2>
          <p>
            {view.run.execution_state} · 版本 {view.run.version} ·{" "}
            {formatMoment(view.run.created_at)}
          </p>
        </div>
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
          <Facts
            fields={[
              { name: "节点数量", value: String(view.steps.length) },
              { name: "结果数量", value: String(view.results.length) },
              { name: "等待数量", value: String(view.waits.length) },
              { name: "事件数量", value: String(view.events.length) },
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
          <RecordTable
            columns={[
              { header: "节点 / Span" },
              { header: "类型" },
              { header: "执行状态" },
              { header: "耗时" },
              { header: "错误 / 回执" },
            ]}
            rows={view.steps.map((step) => ({
              cells: [
                step.node_key,
                step.queue,
                step.status,
                step.started_at && step.finished_at
                  ? `${Math.max(
                      0,
                      new Date(step.finished_at).getTime() -
                        new Date(step.started_at).getTime(),
                    )} ms`
                  : "—",
                step.error?.message ?? step.result_ref ?? "—",
              ],
              record: { node_key: step.node_key },
            }))}
            target="R09"
            onOpen={(row) => {
              const record = row.record as { node_key?: string } | undefined;
              if (record?.node_key) setSelected(record.node_key);
            }}
          />
        </Panel>
      </div>
      {node && (
        <div className="section-space">
          <Panel title={`节点证据 · ${node.node_key}`}>
            <div className="grid-two">
              <div>
                <h3>输入</h3>
                <pre>{JSON.stringify(view.input, null, 2)}</pre>
              </div>
              <div>
                <h3>输出</h3>
                <pre>
                  {JSON.stringify(
                    {
                      status: node.status,
                      version: node.version,
                      result_ref: node.result_ref,
                      blockers: node.blockers,
                    },
                    null,
                    2,
                  )}
                </pre>
              </div>
            </div>
            {node.error && (
              <div className="dev7-alert">{node.error.message}</div>
            )}
          </Panel>
        </div>
      )}
      <div className="section-space">
        <Panel title="运行事件">
          <RecordTable
            columns={[
              { header: "时间" },
              { header: "事件" },
              { header: "说明" },
            ]}
            rows={view.events.map((event) => ({
              cells: [
                formatMoment(event.occurred_at),
                event.event_type,
                event.cursor,
              ],
              record: { event_id: event.event_id },
            }))}
            target="R09"
          />
        </Panel>
      </div>
    </>
  );
}

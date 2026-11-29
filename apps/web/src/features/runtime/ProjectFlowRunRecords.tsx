import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { RunView } from "@senly/contracts";
import type { SchemaDebugView } from "@senly/contracts/runtime";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { PageHead } from "../../shell/ShellChrome";
import { listSchemaDebug } from "../catalog/api";
import { getTechnical, listRuns, listSteps } from "./api";
import type { TechnicalView } from "./api";
import { formatMoment, stateLabel } from "./common";

const continuable = new Set(["Failed", "Expired", "Cancelled"]);
const routeStates = {
  Selected: "已选中",
  Skipped: "未选中",
  Pending: "等待上游",
};

function runState(state: string) {
  if (state === "Pending") return "等待上游";
  if (state === "Skipped") return "未选中";
  return stateLabel(state);
}

function RunDebugRecord({
  record,
  link,
}: {
  record: SchemaDebugView;
  link: (screen: string, parameters?: Record<string, string>) => string;
}) {
  const workflow = record.report.workflow;
  if (!workflow) return null;
  const titles = new Map(
    workflow.steps.map((step) => [step.node_id, step.title]),
  );
  const waiting = workflow.steps.find(
    (step) => step.wait_id && step.state === "WaitingHuman",
  );
  return (
    <section
      className="panel panel-pad section-space"
      aria-label="当前运行记录"
    >
      <div className="studio-row">
        <strong>{record.run_id}</strong>
        <span className="pill">{runState(record.execution_state)}</span>
        <span>
          应用调试 · <code>{workflow.revision_ref}</code>
        </span>
        <Link
          className="text-button"
          to={link("D03", { devrun: record.run_id })}
        >
          查看调试详情
        </Link>
        {continuable.has(record.execution_state) && (
          <Link
            className="text-button"
            to={link("R04", {
              run: record.run_id,
              return: `#${link("F10", { devrun: record.run_id })}`,
            })}
          >
            创建关联的新 Run
          </Link>
        )}
        {waiting?.wait_id && (
          <Link
            className="text-button"
            to={link("R03", {
              run: record.run_id,
              wait: waiting.wait_id,
              return: `#${link("F10", { devrun: record.run_id })}`,
            })}
          >
            处理人工任务
          </Link>
        )}
      </div>
      {workflow.steps.map((step) => (
        <details className="trace-node" key={step.node_id}>
          <summary>
            {step.title} ·{" "}
            {step.elapsed_ms === null ? "耗时未记录" : `${step.elapsed_ms} ms`}{" "}
            <span className="pill">{runState(step.state)}</span>
          </summary>
          <div className="grid-two">
            <div>
              <strong>输入变量</strong>
              {step.input == null ? (
                <p>暂无节点输入。</p>
              ) : (
                <pre>{JSON.stringify(step.input, null, 2)}</pre>
              )}
            </div>
            <div>
              <strong>输出变量</strong>
              {step.output == null ? (
                <p>暂无节点输出。</p>
              ) : (
                <pre>{JSON.stringify(step.output, null, 2)}</pre>
              )}
            </div>
          </div>
          <small>
            节点 {step.node_id}
            {step.result_ref ? ` · 结果 ${step.result_ref}` : ""}
          </small>
        </details>
      ))}
      {!!workflow.edges?.length && (
        <details>
          <summary>本次路径与未执行分支</summary>
          {workflow.edges.map((edge) => (
            <div className="studio-row" key={edge.edge_id}>
              <span>
                {titles.get(edge.source_id) ?? edge.source_id} →{" "}
                {titles.get(edge.target_id) ?? edge.target_id} · {edge.label}
              </span>
              <span className="pill">{routeStates[edge.state]}</span>
            </div>
          ))}
        </details>
      )}
    </section>
  );
}

function RunServiceRecord({
  view,
  link,
}: {
  view: TechnicalView;
  link: (screen: string, parameters?: Record<string, string>) => string;
}) {
  const { run } = view;
  const wait = view.waits.find(
    (item) => item.kind === "HUMAN" && item.status === "Pending",
  );
  const reviewLink = (wait_id: string) =>
    link("R03", {
      run: run.run_id,
      wait: wait_id,
      return: `#${link("F10", { run: run.run_id })}`,
    });
  return (
    <section
      className="panel panel-pad section-space"
      aria-label="当前运行记录"
    >
      <div className="studio-row">
        <strong>{run.run_id}</strong>
        <span className="pill">{runState(run.execution_state)}</span>
        <span>
          运行版本 · <code>{run.manifest_id}</code>
        </span>
        <Link className="text-button" to={link("R09", { run: run.run_id })}>
          查看运行详情
        </Link>
        {wait && (
          <Link className="text-button" to={reviewLink(wait.wait_id)}>
            处理人工任务
          </Link>
        )}
      </div>
      {view.waits
        .filter((item) => item.kind === "HUMAN" && item.decision_ref)
        .map((item) => (
          <div className="studio-row" key={item.wait_id}>
            <span>人工决定</span>
            <Link className="text-button" to={reviewLink(item.wait_id)}>
              <code>{item.decision_ref}</code>
            </Link>
            <span>{formatMoment(item.resolved_at)}</span>
          </div>
        ))}
      {view.steps.map((step) => {
        const elapsed =
          step.started_at && step.finished_at
            ? `${Date.parse(step.finished_at) - Date.parse(step.started_at)} ms`
            : "耗时未记录";
        return (
          <details className="trace-node" key={step.step_id}>
            <summary>
              {step.node_key} · {elapsed}{" "}
              <span className="pill">{runState(step.status)}</span>
            </summary>
            {step.error && <p>{step.error.message}</p>}
            {step.result_ref && (
              <p>
                结果引用 <code>{step.result_ref}</code>
              </p>
            )}
            <Link
              className="text-button"
              to={link("R09", { run: run.run_id, node: step.node_key })}
            >
              查看节点证据
            </Link>
          </details>
        );
      })}
      {continuable.has(run.execution_state) && !view.admission.schema_debug && (
        <div className="form-actions">
          <Link className="button" to={link("R04", { run: run.run_id })}>
            创建关联的新 Run
          </Link>
          <small>原 Run 保持终态，业务幂等键继续保留。</small>
        </div>
      )}
    </section>
  );
}

type HistoryEntry = {
  id: string;
  created: string;
  state: string;
  run?: RunView;
  debug?: SchemaDebugView;
};

function ServiceNodeCount({ screen, run }: { screen: ScreenProps; run: RunView }) {
  const cell = useRef<HTMLTableCellElement>(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    if (!cell.current || visible) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry?.isIntersecting) setVisible(true);
    });
    observer.observe(cell.current);
    return () => observer.disconnect();
  }, [visible]);
  const steps = useQuery({
    queryKey: resourceKey(screen.context, "flow-run-node-count", [run.run_id, run.version]),
    enabled: visible,
    queryFn: async ({signal}) => {
      const page = await listSteps(screen.api, run.run_id, signal);
      if (page.items.some(step => step.run_id !== run.run_id ||
        step.environment_id !== run.environment_id || step.organization_id !== run.organization_id))
        throw new Error("节点记录与原运行不一致");
      return page.items.length;
    },
  });
  return <td ref={cell}>
    {steps.isError ? <ErrorPanel error={steps.error} onRead={steps.refetch} /> :
      steps.isSuccess ? steps.data : <span aria-label="等待读取节点数">—</span>}
  </td>;
}

export default function ProjectFlowRunRecords({
  screen,
  projectId,
  applicationId,
  canDebug,
  route,
  navigationBar,
}: {
  screen: ScreenProps;
  projectId: string;
  applicationId: string;
  canDebug: boolean;
  route: (screen: string) => string;
  navigationBar: ReactNode;
}) {
  const { api, context, params, navigation } = screen;
  const client = useQueryClient();
  const debugId = params.get("devrun");
  const serviceId = params.get("run");
  const scopeFilters = { project_id: projectId, application_id: applicationId };
  const serviceKey = resourceKey(context, "project-flow-runs", scopeFilters);
  const debugKey = resourceKey(
    context,
    "project-workflow-debug-records",
    scopeFilters,
  );
  const link = (target: string, parameters: Record<string, string> = {}) => {
    const query = new URLSearchParams(route(target).split("?")[1]);
    for (const [key, value] of Object.entries(parameters))
      query.set(key, value);
    return `/${target}?${query.toString()}`;
  };
  const inScope = (run: RunView) =>
    run.environment_id === context.environment_id &&
    run.organization_id === context.organization_id;
  const service = useInfiniteQuery({
    queryKey: serviceKey,
    initialPageParam: null as string | null,
    queryFn: async ({ signal, pageParam }) => {
      const page = await listRuns(api, signal, {
        ...scopeFilters,
        limit: 20,
        cursor: pageParam,
      });
      const rows = page.items.map((run): HistoryEntry => {
        if (!inScope(run)) throw new Error("运行与当前授权范围不一致");
        return { id: run.run_id, created: run.created_at, state: run.execution_state, run };
      });
      return { rows, cursor: page.next_cursor };
    },
    getNextPageParam: (last) => last.cursor,
  });
  const debug = useInfiniteQuery({
    queryKey: debugKey,
    enabled: canDebug,
    initialPageParam: null as string | null,
    queryFn: ({ signal, pageParam }) =>
      listSchemaDebug(api, applicationId, signal, {
        limit: 20,
        cursor: pageParam,
      }),
    getNextPageParam: (last) => last.next_cursor ?? null,
  });
  const selectedDebug = useQuery({
    queryKey: resourceKey(context, "project-workflow-debug-record", {
      ...scopeFilters,
      run_id: debugId,
    }),
    enabled: canDebug && debugId !== null,
    queryFn: async ({ signal }) => {
      if (debugId === null) throw new Error("缺少原调试编号");
      const data = await listSchemaDebug(api, applicationId, signal, {
        runId: debugId,
      });
      const [record] = data.items;
      if (!record || record.run_id !== debugId || !record.report.workflow)
        throw new Error("当前应用范围没有所选调试记录");
      return record;
    },
  });
  const records = new Map<string, HistoryEntry>();
  for (const page of service.data?.pages ?? [])
    for (const row of page.rows) records.set(row.id, row);
  for (const page of (canDebug ? debug.data?.pages : undefined) ?? []) {
    for (const record of page.items) {
      if (!record.report.workflow) continue;
      records.set(record.run_id, {
        id: record.run_id,
        created: record.created_at,
        state: record.execution_state,
        debug: record,
      });
    }
  }
  const rows = [...records.values()].sort(
    (left, right) =>
      Date.parse(right.created) - Date.parse(left.created) ||
      right.id.localeCompare(left.id),
  );
  const defaultRecord =
    debugId === null && serviceId === null ? rows[0] : undefined;
  const activeService =
    serviceId ?? (defaultRecord?.debug ? null : (defaultRecord?.id ?? null));
  const selectedService = useQuery({
    queryKey: resourceKey(context, "project-flow-run", {
      ...scopeFilters,
      run_id: activeService,
    }),
    enabled: activeService !== null,
    queryFn: async ({ signal }) => {
      if (activeService === null) throw new Error("缺少原运行编号");
      if (!records.has(activeService)) {
        const scoped = await listRuns(api, signal, {
          ...scopeFilters,
          search: activeService,
          limit: 1,
        });
        if (
          !scoped.items.some(
            (item) => item.run_id === activeService && inScope(item),
          )
        )
          throw new Error("当前项目和应用没有所选运行");
      }
      const view = await getTechnical(api, activeService, signal);
      if (view.run.run_id !== activeService || !inScope(view.run))
        throw new Error("运行详情与原运行不一致");
      return view;
    },
  });
  const debugRecord = canDebug
    ? debugId
      ? selectedDebug.data
      : defaultRecord?.debug
    : undefined;
  const selected = debugId ?? serviceId ?? defaultRecord?.id;
  const loading = service.isPending || (canDebug && debug.isPending);

  return (
    <>
      <PageHead
        title="运行历史与日志"
        breadcrumb={navigation?.breadcrumb ?? []}
        actions={
          <Link className="button primary" to={link("F02")}>
            运行调试
          </Link>
        }
      />
      {navigationBar}
      {loading && <StatusPanel state="loading" />}
      {service.isError && <ErrorPanel error={service.error} />}
      {debug.isError && <ErrorPanel error={debug.error} />}
      {(service.isError || debug.isError) && (
        <button
          className="button"
          type="button"
          onClick={() => {
            void client.resetQueries({ queryKey: serviceKey, exact: true });
            if (canDebug)
              void client.resetQueries({ queryKey: debugKey, exact: true });
          }}
        >
          重新读取运行目录
        </button>
      )}
      <section className="panel">
        <div className="table-wrap">
          <table aria-label="流程运行记录">
            <thead>
              <tr>
                <th>Run</th>
                <th>开始时间</th>
                <th>状态</th>
                <th>节点</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>
                    <code>{row.id}</code>
                  </td>
                  <td>{formatMoment(row.created)}</td>
                  <td>
                    <span className="pill">{runState(row.state)}</span>
                  </td>
                  {row.run ? <ServiceNodeCount screen={screen} run={row.run} /> :
                    <td>{row.debug?.report.workflow?.steps.length}</td>}
                  <td>
                    <Link
                      className="text-button"
                      aria-current={selected === row.id ? "true" : undefined}
                      to={link(
                        "F10",
                        row.debug ? { devrun: row.id } : { run: row.id },
                      )}
                    >
                      查看本次记录
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!loading &&
          !service.isError &&
          !debug.isError &&
          rows.length === 0 && (
            <div className="empty">
              <h3>暂无运行记录</h3>
              <p>从编排页发起调试。</p>
            </div>
          )}
        {(service.hasNextPage || (canDebug && debug.hasNextPage)) && (
          <div className="form-actions">
            <button
              className="button"
              type="button"
              disabled={service.isFetchingNextPage || debug.isFetchingNextPage}
              onClick={() => {
                if (service.hasNextPage) void service.fetchNextPage();
                if (canDebug && debug.hasNextPage) void debug.fetchNextPage();
              }}
            >
              加载更多运行
            </button>
          </div>
        )}
      </section>
      {((debugId && canDebug && selectedDebug.isLoading) ||
        (activeService && selectedService.isLoading)) && (
        <StatusPanel state="loading" />
      )}
      {debugId && !canDebug && (
        <StatusPanel state="denied">当前没有应用调试权限。</StatusPanel>
      )}
      {selectedDebug.isError && <ErrorPanel error={selectedDebug.error} />}
      {selectedService.isError && <ErrorPanel error={selectedService.error} />}
      {debugRecord && <RunDebugRecord record={debugRecord} link={link} />}
      {selectedService.data && (
        <RunServiceRecord view={selectedService.data} link={link} />
      )}
    </>
  );
}

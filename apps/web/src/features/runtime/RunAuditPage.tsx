import { useState } from "react";
import { parseRoute } from "../../app/routes";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ActionLink,
  Facts,
  PageHead,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { listArtifacts } from "../assets/api";
import { getRun, listRunAudit } from "./api";
import { formatMoment, stateLabel, useLoad } from "./common";

type RunAuditProps = ScreenProps & { runId: string };

function ArtifactVersions({ api, context, runId }: RunAuditProps) {
  const [cursor, setCursor] = useState<string | undefined>();
  const data = useLoad(
    (signal) =>
      listArtifacts(api, { source_run_id: runId, cursor, limit: 20 }, signal),
    [api, runId, cursor],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  if (
    data.data.items.some(
      (item) =>
        item.environment_id !== context.environment_id ||
        item.organization_id !== context.organization_id ||
        item.source_run_id !== runId,
    )
  )
    throw new Error("成果版本与当前任务范围不一致");

  return (
    <>
      <Facts
        fields={[
          {
            name: "成果版本",
            value:
              data.data.items
                .map((item) => `${item.artifact_id} ${item.artifact_version}`)
                .join("；") || "尚无成果",
          },
        ]}
      />
      <PageControls
        name="成果"
        cursor={cursor}
        next={data.data.next_cursor}
        setCursor={setCursor}
      />
    </>
  );
}

function PageControls({
  name,
  cursor,
  next,
  setCursor,
}: {
  name: string;
  cursor: string | undefined;
  next: string | null;
  setCursor: (value: string | undefined) => void;
}) {
  if (cursor === undefined && next === null) return null;
  return (
    <div className="form-actions" aria-label={`${name}分页`}>
      <button
        className="button"
        type="button"
        disabled={cursor === undefined}
        onClick={() => setCursor(undefined)}
      >
        返回第一页
      </button>
      <button
        className="button"
        type="button"
        disabled={next === null}
        onClick={() => setCursor(next ?? undefined)}
      >
        下一页{name}
      </button>
    </div>
  );
}

function AuditOfRun(props: RunAuditProps) {
  const { api, context, navigation, params, runId } = props;
  const step = params.get("step");
  const span = params.get("span");
  const [cursor, setCursor] = useState<string | undefined>();
  const data = useLoad(
    (signal) =>
      Promise.all([
        getRun(api, runId, signal),
        listRunAudit(api, runId, cursor, signal, {
          step_id: step,
          span_id: span,
        }),
      ]),
    [api, runId, cursor, step, span],
  );
  const target = (screen: string) =>
    `#${screen}?run=${encodeURIComponent(runId)}`;
  const requestedReturn = params.get("return");
  const returnWait = new URLSearchParams(requestedReturn?.split("?")[1]).get(
    "wait",
  );
  const recoveryReturn = returnWait
    ? `${target("L17")}&wait=${encodeURIComponent(returnWait)}`
    : target("L17");
  const nodeReturn =
    requestedReturn && /^#\/?R06\?/.test(requestedReturn)
      ? parseRoute(requestedReturn).params
      : null;
  const originalNode =
    nodeReturn !== null &&
    step !== null &&
    nodeReturn.get("run") === runId &&
    nodeReturn.get("step") === step &&
    nodeReturn.get("span") === span;
  const back =
    requestedReturn &&
    (originalNode ||
      [target("R02"), target("R05"), recoveryReturn].includes(requestedReturn))
      ? requestedReturn
      : target("R02");
  const [run, audit] = data.status === "ready" ? data.data : [];
  if (
    run &&
    audit &&
    (run.run_id !== runId ||
      run.environment_id !== context.environment_id ||
      run.organization_id !== context.organization_id ||
      audit.items.some(
        (item) =>
          item.run_id !== runId ||
          (step !== null && item.step_id !== step) ||
          (span !== null && item.span_id !== span) ||
          item.environment_id !== context.environment_id ||
          item.organization_id !== context.organization_id,
      ))
  )
    throw new Error("审计记录与当前任务范围不一致");

  return (
    <>
      <PageHead
        title="受控执行证据"
        breadcrumb={navigation?.breadcrumb}
        backHref={back}
        actions={
          <>
            <ActionLink href="#R01" label="返回任务列表" />
            <ActionLink href={target("R05")} label="执行链路" />
            <ActionLink href={target("R03")} label="处理任务" />
          </>
        }
      />
      {navigation?.secondary}
      {data.status === "loading" && <StatusPanel state="loading" />}
      {data.status === "error" && <ErrorPanel error={data.error} />}
      {run && audit && (
        <>
          <div className="state-strip" aria-label="任务四项状态">
            <Pill value={`执行：${stateLabel(run.execution_state)}`} />
            <Pill
              value={`业务：${run.business_state.state ?? "尚未取得业务状态"}`}
            />
            <Pill value={`计量：${run.metering_state}`} />
            <Pill value={`审计：${run.audit_state}`} />
            <ActionLink
              href={target("R08")}
              label="核查状态"
              kind="text-button"
            />
          </div>
          <div className="object-line">
            <strong>{run.run_id}</strong>
            <span>
              发布清单 {run.manifest_id} · {run.initiator_id}
            </span>
            {run.resumed_from_run_id && (
              <span>继续自 {run.resumed_from_run_id}</span>
            )}
          </div>
          <Panel title="审计事件">
            {audit.items.length === 0 ? (
              <div className="empty">
                <p>当前任务暂无审计事件。</p>
              </div>
            ) : (
              <ol className="timeline">
                {audit.items.map((event) => (
                  <li key={event.event_id}>
                    <span className="timeline-dot">{event.sequence}</span>
                    <div>
                      <div className="timeline-title">
                        <strong>{event.event_type}</strong>
                        <time dateTime={event.occurred_at}>
                          {formatMoment(event.occurred_at)}
                        </time>
                      </div>
                      <p>
                        {stateLabel(event.outcome)} · {event.object_ref} · 版本{" "}
                        {event.object_version}
                      </p>
                      <small className="caption">
                        {event.event_id} · {event.actor_id}
                      </small>
                      {event.evidence_refs.length > 0 && (
                        <ul aria-label="原证据引用">
                          {event.evidence_refs.map((reference, index) => (
                            <li key={`${index}-${reference}`}>{reference}</li>
                          ))}
                        </ul>
                      )}
                      {event.correction_of && (
                        <p>
                          更正事件 {event.correction_of} ·{" "}
                          {event.correction_reason}
                        </p>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            )}
            <PageControls
              name="审计事件"
              cursor={cursor}
              next={audit.next_cursor}
              setCursor={setCursor}
            />
            <Facts
              fields={[
                {
                  name: "业务标识",
                  value: run.business_state.object_id ?? "尚未取得",
                },
                { name: "运行版本", value: run.manifest_id },
                { name: "审计状态", value: run.audit_state },
              ]}
            />
            <ArtifactVersions {...props} />
          </Panel>
        </>
      )}
    </>
  );
}

export default function RunAuditPage(props: ScreenProps) {
  const runId = props.params.get("run") ?? props.context.object_id;
  if (!runId) return <ErrorPanel error={new Error("缺少任务编号")} />;
  return (
    <AuditOfRun
      key={`${props.context.request_epoch}:${runId}:${props.params.get("step")}:${props.params.get("span")}`}
      {...props}
      runId={runId}
    />
  );
}

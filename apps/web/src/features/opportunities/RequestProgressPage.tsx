import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  Facts,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { getRequest } from "./api";
import { formatDateTime, scopeOf } from "./support";

const STAGES = ["需求提交", "需求评估", "开发交付", "业务验收", "投入使用"];

function stageIndex(status: string): number {
  switch (status) {
    case "Draft":
    case "PendingMaterial":
      return 0;
    case "Evaluating":
    case "OnHold":
      return 1;
    case "Developing":
      return 2;
    case "AwaitingAcceptance":
      return 3;
    case "Delivered":
      return 4;
    default:
      return 0;
  }
}

export function RequestProgressPage({ context, api, params, workbench }: ScreenProps) {
  const request_id = params.get("request");
  const scope = scopeOf(workbench);
  const request = useQuery({
    queryKey: resourceKey(context, "opportunity-request", { request_id }),
    queryFn: ({ signal }) => getRequest(api, request_id ?? "", scope, signal),
    enabled: request_id !== null,
  });
  if (request_id === null) {
    return (
      <StatusPanel state="empty">
        <p>请选择一条需求记录</p>
        <Link to="/B01">返回我的需求</Link>
      </StatusPanel>
    );
  }
  if (request.isPending) return <StatusPanel state="loading" />;
  if (request.isError) return <ErrorPanel error={request.error} />;
  if (!request.data) return <StatusPanel state="empty" />;
  const current = request.data;
  const mine = current.owner_id === context.principal_id;
  const reached = stageIndex(current.status);
  return (
    <section aria-label="需求进度">
      <section className="panel panel-pad">
        <div className="panel-head">
          <div>
            <span className="eyebrow">
              {current.request_number} · r{current.version}
            </span>
            <h2>{current.title}</h2>
          </div>
          <Pill value={current.status_label} />
        </div>
        <ol className="work7-progress">
          {STAGES.map((stage, index) => (
            <li
              key={stage}
              className={index <= reached ? "reached" : undefined}
            >
              <span>{index + 1}</span>
              {stage}
            </li>
          ))}
        </ol>
        <Facts
          fields={{
            提交人: current.owner_name,
            所属部门: current.department,
            使用入口: current.system,
            适用范围: current.scope,
            当前处理人: current.assignee_name ?? "待分配",
            计划完成: current.due_date,
            更新时间: formatDateTime(current.updated_at),
          }}
        />
        <div className="form-actions">
          {mine && current.can_supplement ? (
            <Link
              className="button primary"
              to={`/B02?request=${encodeURIComponent(current.request_id)}`}
            >
              补充需求材料
            </Link>
          ) : null}
          {mine && current.can_accept ? (
            <Link
              className="button primary"
              to={`/B26?request=${encodeURIComponent(current.request_id)}`}
            >
              开始验收
            </Link>
          ) : null}
          <Link className="button" to="/B01">
            返回需求列表
          </Link>
        </div>
      </section>
      <div className="grid-two section-space">
        <Panel title="业务目标">
          <p>{current.goal}</p>
        </Panel>
        <Panel title="验收依据">
          <p>{current.acceptance}</p>
          <div className="work7-files">
            {current.attachments.map((attachment) => (
              <span key={attachment}>{attachment}</span>
            ))}
          </div>
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="处理记录">
          <ol className="work7-timeline">
            {current.timeline
              .slice()
              .reverse()
              .map((entry) => (
                <li key={`${entry.at}-${entry.title}`}>
                  <small>
                    {formatDateTime(entry.at)} · {entry.actor_name}
                  </small>
                  <strong>{entry.title}</strong>
                  <p>{entry.note}</p>
                </li>
              ))}
          </ol>
        </Panel>
      </div>
      {current.versions.length > 0 ? (
        <div className="section-space">
          <Panel title="材料版本">
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">版本</th>
                    <th scope="col">保存时间</th>
                    <th scope="col">当时状态</th>
                    <th scope="col">业务目标</th>
                  </tr>
                </thead>
                <tbody>
                  {current.versions.map((version) => (
                    <tr key={version.revision}>
                      <td>r{version.revision}</td>
                      <td>{formatDateTime(version.created_at)}</td>
                      <td>
                        <Pill value={version.status_label} />
                      </td>
                      <td>{version.goal}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      ) : null}
    </section>
  );
}

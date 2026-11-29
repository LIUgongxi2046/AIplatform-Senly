import type { RunView } from "@senly/contracts";
import type { ScreenProps } from "../../app/SenlyApplication";
import { routeHref } from "../../app/routes";
import {
  ActionLink,
  PageHead,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { sharedValidator } from "../../lib/schema";
import { ArtifactPreview } from "./ArtifactPreview";
import { listArtifacts, listRuns } from "./api";
import { useLoad } from "./common";
import { screenDefinition } from "./screens-data";

const screen = screenDefinition("D11");
const projectId = sharedValidator<string>("UUID");

export default function ArtifactsPage({
  api,
  context,
  params,
  navigation,
}: ScreenProps) {
  const project = params.get("project");
  const application = params.get("application");
  const runs = useLoad(
    (signal) => listRuns(api, signal, { limit: 50, project_id: project, application_id: application }),
    [api, context.request_epoch, project, application],
  );
  const runId =
    params.get("run") ??
    (runs.status === "ready" ? runs.data.items[0]?.run_id : undefined);
  const projectParams = new URLSearchParams();
  if (project !== null) projectParams.set("project", project);
  return (
    <div className="dev7">
      <PageHead
        title={screen.title}
        breadcrumb={navigation?.breadcrumb}
        actions={
          <>
            <ActionLink
              href={`#${routeHref("D10", projectParams)}`}
              label="代码Agent"
            />
            <ActionLink
              href={`#${routeHref("R01", projectParams)}`}
              label="项目运行"
            />
          </>
        }
      />
      {navigation?.secondary}
      {runs.status === "loading" ? (
        <StatusPanel state="loading" />
      ) : runs.status === "error" ? (
        <ErrorPanel error={runs.error} onRead={runs.reload} />
      ) : runId ? (
        <RunArtifactList
          key={`${context.request_epoch}:${runId}`}
          api={api}
          runId={runId}
          runs={runs.data.items}
          params={params}
        />
      ) : (
        <StatusPanel state="empty">
          <p>当前范围没有运行产物。</p>
        </StatusPanel>
      )}
    </div>
  );
}

function RunArtifactList({
  api,
  runId,
  runs,
  params,
}: {
  api: ScreenProps["api"];
  runId: string;
  runs: RunView[];
  params: URLSearchParams;
}) {
  const artifacts = useLoad(
    (signal) => listArtifacts(api, runId, signal),
    [api, runId],
  );
  const items = artifacts.status === "ready" ? artifacts.data.items : [];
  const resultRef = params.get("result");
  const selected = items.find((item) => item.result_ref === resultRef);
  const artifactHref = (nextRun: string, result?: string) => {
    const search = new URLSearchParams(params);
    search.set("run", nextRun);
    if (result === undefined) search.delete("result");
    else search.set("result", result);
    return `#${routeHref("D11", search)}`;
  };
  return (
    <>
      <Panel title="结构化运行产物">
        {artifacts.status === "loading" ? (
          <StatusPanel state="loading" />
        ) : artifacts.status === "error" ? (
          <ErrorPanel error={artifacts.error} />
        ) : items.length === 0 ? (
          <StatusPanel state="empty">
            <p>当前范围没有记录。</p>
          </StatusPanel>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {["产物", "来源Run", "版本", "状态", "操作"].map((header) => (
                    <th key={header} scope="col">
                      {header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const currentArtifact = artifactHref(
                    item.run_id,
                    item.result_ref,
                  );
                  const technicalParams = new URLSearchParams({
                    run: item.run_id,
                    result: item.result_ref,
                    return: currentArtifact,
                  });
                  const project = params.get("project");
                  if (projectId(project))
                    technicalParams.set("project", project);
                  return (
                    <tr key={item.result_ref}>
                      <td>
                        <button
                          type="button"
                          className="table-record"
                          onClick={() => {
                            window.location.hash = currentArtifact;
                          }}
                        >
                          {item.label} · {item.result_ref.slice(0, 8)}
                        </button>
                      </td>
                      <td>{item.run_id}</td>
                      <td>{item.version}</td>
                      <td>
                        <Pill value="已生成" />
                      </td>
                      <td>
                        <ActionLink
                          href={`#${routeHref("R09", technicalParams)}`}
                          label="查看输入与产物"
                          kind="text-button"
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      <div className="section-space">
        <Panel title="产物内容">
          {selected ? (
            <ArtifactPreview
              key={selected.result_ref}
              api={api}
              artifact={selected}
            />
          ) : artifacts.status === "ready" && resultRef !== null ? (
            <ErrorPanel error={new Error("所选产物不属于当前运行")} />
          ) : (
            <p>选择一条产物记录读取服务端结果内容。</p>
          )}
        </Panel>
        <label className="field" htmlFor="artifact-run">
          来源运行
          <select
            id="artifact-run"
            value={runId}
            onChange={(event) => {
              window.location.hash = artifactHref(event.target.value);
            }}
          >
            {!runs.some((item) => item.run_id === runId) && (
              <option value={runId}>{runId}</option>
            )}
            {runs.map((item) => (
              <option key={item.run_id} value={item.run_id}>
                {item.run_id}
              </option>
            ))}
          </select>
        </label>
      </div>
    </>
  );
}

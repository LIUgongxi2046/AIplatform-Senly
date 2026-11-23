import { useState } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, Panel, StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { listArtifacts } from "../assets/api";
import { label } from "../assets/labels";
import { useLoad } from "./common";

export function RunArtifactsPanel({
  api,
  context,
  runId,
}: Pick<ScreenProps, "api" | "context"> & { runId: string }) {
  const [cursor, setCursor] = useState<string | undefined>();
  const [readAttempt, setReadAttempt] = useState(0);
  const artifacts = useLoad(
    (signal) =>
      listArtifacts(api, { source_run_id: runId, cursor, limit: 8 }, signal),
    [api, runId, cursor, readAttempt],
  );
  if (artifacts.status === "loading")
    return (
      <Panel title="关联成果">
        <StatusPanel state="loading" />
      </Panel>
    );
  if (artifacts.status === "error")
    return (
      <Panel title="关联成果">
        <ErrorPanel error={artifacts.error} />
        <button
          className="button"
          type="button"
          onClick={() => setReadAttempt((value) => value + 1)}
        >
          重新读取成果
        </button>
      </Panel>
    );
  if (
    artifacts.data.items.some(
      (item) =>
        item.source_run_id !== runId ||
        item.environment_id !== context.environment_id ||
        item.organization_id !== context.organization_id,
    )
  )
    throw new Error("关联成果与当前任务范围不一致");
  return (
    <Panel title="关联成果">
      {artifacts.data.items.length === 0 && <p>当前任务尚未生成可交付成果。</p>}
      {artifacts.data.items.map((item) => (
        <div className="insight-row" key={item.artifact_id}>
          <span className="icon-tile">
            <Icon name="file-text" />
          </span>
          <div>
            <h3>{item.purpose}</h3>
            <p>
              {item.artifact_id} · {item.artifact_version} ·{" "}
              {label(item.status)}
            </p>
            <ActionLink
              href={`#W13?artifact=${encodeURIComponent(item.artifact_id)}&version=${encodeURIComponent(item.artifact_version)}`}
              label="查看当前成果"
            />
          </div>
        </div>
      ))}
      {(cursor !== undefined || artifacts.data.next_cursor !== null) && (
        <div className="form-actions" aria-label="关联成果分页">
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
            disabled={artifacts.data.next_cursor === null}
            onClick={() => setCursor(artifacts.data.next_cursor ?? undefined)}
          >
            下一页成果
          </button>
        </div>
      )}
    </Panel>
  );
}

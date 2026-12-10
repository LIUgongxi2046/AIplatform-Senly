import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import type {
  HarnessProfileRevision, TrajectoryReplayDiff, TrajectorySnapshot,
} from "@senly/contracts/governance-upgrade-v1.8.0";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { useHarnessList, useHarnessWrite } from "./data";
import { Pill } from "./elements";
import { MOUNT_POINT_META, ReplayDiffComparison } from "./harness-visuals";

export default function TrajectoryPage(props: ScreenProps) {
  const snapshots = useHarnessList<TrajectorySnapshot>(props, "trajectories", "TrajectorySnapshot");
  const profiles = useHarnessList<HarnessProfileRevision>(props, "profiles", "HarnessProfileRevision");
  const [selected, setSelected] = useState(props.params.get("record"));
  const write = useHarnessWrite(props);
  const replay = useMutation({
    mutationFn: ({ snapshotId, profileId, fixed }: {
      snapshotId: string; profileId: string; fixed: boolean;
    }) => write<TrajectoryReplayDiff>(`trajectories/${snapshotId}/replay`, {
      snapshot_id: snapshotId, target_profile_id: profileId, fix_tool_observations: fixed,
    }, "TrajectoryReplayDiff"),
  });
  const sourceRun = props.params.get("run");
  const items = snapshots.data ?? [];
  const current = items.find(item => item.snapshot_id === selected)
    ?? (sourceRun ? items.find(item => item.run_id === sourceRun) : items[0]);
  if (props.workbench === "employee") return <StatusPanel state="denied" />;
  if (snapshots.error) return <ErrorPanel error={snapshots.error} onRead={snapshots.refetch} />;
  if (snapshots.isPending) return <StatusPanel state="loading" />;
  if (!current) return <StatusPanel state="empty" title="当前范围没有可查看的轨迹快照" />;

  return <div className="gov-split">
    <section className="panel panel-pad">
      <div className="panel-head">
        <h2>TrajectorySnapshot 时间线</h2>
        <select id="traj-select" className="gov-state-select" aria-label="选择轨迹快照"
          value={current.snapshot_id} onChange={event => {
            setSelected(event.currentTarget.value);
            replay.reset();
          }}>
          {items.map(item => <option key={item.snapshot_id} value={item.snapshot_id}>
            轨迹 #{item.snapshot_id.slice(0, 8)} · {item.steps[0]?.node_name ?? "执行记录"} ({item.final_status} · {item.steps.length} 步)
          </option>)}
        </select>
      </div>
      <div className="gov-replay-summary">
        <Pill value={current.final_status} />
        <span>步骤 {current.steps.length}</span>
        <span>总 Token {current.total_tokens.toLocaleString()}</span>
        <span>Profile 修订 {current.profile_revision}</span>
      </div>
      <ol className="timeline">
        {current.steps.map(step => <li key={step.step_index}>
          <span className="timeline-dot">{step.step_index}</span>
          <div>
            <div className="timeline-title">
              <strong>{step.node_name}</strong>
              {step.mount_point && <span className="pill blue">{MOUNT_POINT_META[step.mount_point].title}</span>}
              <Pill value={step.hook_decision} />
            </div>
            <p>{step.summary}</p>
            <details><summary>观察摘要</summary><code>{step.observation_digest}</code></details>
          </div>
        </li>)}
      </ol>
    </section>
    <aside className="panel panel-pad">
      <div className="panel-head"><h2>确定性回放对比（REPLAY）</h2><span className="pill amber">隔离执行</span></div>
      <form onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        replay.mutate({
          snapshotId: current.snapshot_id, profileId: String(fields.get("target")),
          fixed: fields.has("fixed"),
        });
      }}>
      <div className="form-grid one-column">
        <label className="field"><span>基线修订</span><input type="text" readOnly value={current.profile_revision} /></label>
        <label className="field"><span>目标对比 Profile</span>
          <select id="replay-target" name="target" required>{profiles.data?.map(profile => <option value={profile.profile_id}
            key={profile.profile_id}>{profile.code} ({profile.revision})</option>)}</select>
        </label>
        <label className="switch-field"><span>固定历史工具观察结果（确定性对比）</span>
          <input type="checkbox" id="replay-fixed" name="fixed" defaultChecked required />
        </label>
      </div>
      <div className="form-actions">
        <button className="button primary" type="submit"
          disabled={replay.isPending || !profiles.data?.length}>执行回放并生成 Diff</button>
      </div>
      </form>
      {replay.error && <ErrorPanel error={replay.error} operation="write" />}
      {replay.data && <ReplayDiffComparison diff={replay.data} steps={current.steps} />}
    </aside>
  </div>;
}

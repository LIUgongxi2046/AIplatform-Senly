import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import type {
  HarnessProfileRevision, TrajectoryReplayDiff, TrajectorySnapshot,
} from "@senly/contracts/governance-upgrade-v1.8.0";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { useHarnessList, useHarnessWrite } from "./data";
import { Pill } from "./elements";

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
            {item.snapshot_id} · {item.run_id} ({item.final_status})
          </option>)}
        </select>
      </div>
      <ol className="timeline">
        {current.steps.map(step => <li key={step.step_index}>
          <span className="timeline-dot">{step.step_index}</span>
          <div>
            <div className="timeline-title"><strong>{step.node_name}</strong><Pill value={step.hook_decision} /></div>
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
      {replay.data && <section className="section-space">
        <h3>固定 Hook 观察对比</h3>
        <p>外部写入次数 {replay.data.external_write_count}</p>
        {replay.data.step_diffs.map(step => <div className="gov-rule-row" key={step.step_index}>
          <div><strong>步骤 {step.step_index}</strong><p>{step.base_summary}</p><p>{step.replay_summary}</p></div>
          <Pill value={step.diff_kind} />
        </div>)}
      </section>}
    </aside>
  </div>;
}

import type { SandboxExecutionRecord, SandboxProfileDefinition } from "@senly/contracts/governance-upgrade-v1.8.0";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { useHarnessList } from "./data";
import { EmptyRow, Pill } from "./elements";

export default function SandboxPage(props: ScreenProps) {
  const profiles = useHarnessList<SandboxProfileDefinition>(props, "sandboxes", "SandboxProfileDefinition");
  const jobs = useHarnessList<SandboxExecutionRecord>(props, "sandboxes/runs", "SandboxExecutionRecord");
  if (props.workbench === "employee") return <StatusPanel state="denied" />;
  return <>
    <div className="gov-split">
      <section className="panel">
        <div className="panel-head panel-pad"><h2>OSS07 隔离沙箱 Profile</h2></div>
        {profiles.error && <ErrorPanel error={profiles.error} onRead={profiles.refetch} />}
        {profiles.isPending && <StatusPanel state="loading" />}
        {profiles.data && <div className="table-wrap"><table>
          <thead><tr><th>Profile</th><th>运行时</th><th>镜像摘要</th><th>资源配额</th><th>网络策略</th><th>超时</th></tr></thead>
          <tbody>{profiles.data.length === 0 && <EmptyRow columns={6} />}
            {profiles.data.map(profile => <tr key={profile.sandbox_profile_id}>
              <td><strong>{profile.code}</strong></td><td>{profile.runtime_kind}</td>
              <td><code>{profile.image_digest}</code></td><td>{profile.cpu_millicores}m / {profile.memory_mib} MiB</td>
              <td><Pill value={profile.network_policy} /></td><td>{profile.timeout_sec}s</td>
            </tr>)}</tbody>
        </table></div>}
      </section>
      <aside className="panel panel-pad">
        <div className="panel-head"><h2>沙箱安全边界说明</h2><span className="pill blue">OSS07</span></div>
        <p className="muted">查看镜像摘要、资源配额、退出状态及目录清理回执。</p>
      </aside>
    </div>
    <div className="panel section-space">
      <div className="panel-head panel-pad"><h2>沙箱执行与销毁清理台账</h2></div>
      {jobs.error && <ErrorPanel error={jobs.error} onRead={jobs.refetch} />}
      {jobs.isPending && <StatusPanel state="loading" />}
      {jobs.data && <div className="table-wrap"><table>
        <thead><tr><th>作业编号</th><th>Profile</th><th>关联 Run</th><th>启动时点</th><th>耗时</th><th>退出码</th><th>清理状态</th></tr></thead>
        <tbody>{jobs.data.length === 0 && <EmptyRow columns={7} />}
          {jobs.data.map(job => <tr key={job.job_id}>
            <td title={job.job_id}>作业 #{job.job_id.slice(0, 8)}</td>
            <td>{profiles.data?.find(p => p.sandbox_profile_id === job.sandbox_profile_id)?.code ?? `沙箱 #${job.sandbox_profile_id.slice(0, 8)}`}</td>
            <td title={job.run_id}>任务 #{job.run_id.slice(0, 8)}</td><td>{new Date(job.started_at).toLocaleString()}</td>
            <td>{job.finished_at === null ? "—" : `${Date.parse(job.finished_at) - Date.parse(job.started_at)} ms`}</td>
            <td>{job.exit_code ?? "—"}</td><td><Pill value={job.cleanup_status} /></td>
          </tr>)}</tbody>
      </table></div>}
    </div>
  </>;
}

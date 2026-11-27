import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { Facts, Panel, Pill, StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { listAdoption, listAdoptionTasks, type AdoptionKind } from "./api";

const KIND_LABELS: Record<AdoptionKind, string> = {
  UNUSED: "未使用",
  ORIGINAL: "原样采用",
  MODIFIED: "修改后采用",
  ABANDONED: "已放弃",
  REFUSED: "已拒绝",
  ASSISTED: "协助完成",
};

function statusOf(record: { observation: { business_complete: boolean; quality_accepted: boolean; adoption: AdoptionKind } }): string {
  if (record.observation.quality_accepted) return "业务认可";
  if (record.observation.business_complete) return "业务完成";
  if (record.observation.adoption === "ORIGINAL" || record.observation.adoption === "MODIFIED")
    return "已采用";
  return KIND_LABELS[record.observation.adoption];
}

export function BusinessEffectPage({ context, api, params }: ScreenProps) {
  const business = params.get("business") ?? "";
  const cohorts = useQuery({
    queryKey: resourceKey(context, "adoption-cohorts", { limit: 1 }),
    queryFn: ({ signal }) => listAdoption(api, { limit: 1 }, signal),
  });
  const cohort = cohorts.data?.items[0] ?? null;
  const tasks = useQuery({
    queryKey: resourceKey(context, "adoption-task-detail", {
      cohort: cohort?.resource_id ?? null,
      search: business,
    }),
    queryFn: ({ signal }) =>
      listAdoptionTasks(
        api,
        cohort?.resource_id ?? "",
        { search: business, limit: 1 },
        signal,
      ),
    enabled: cohort !== null && business !== "",
  });
  if (cohorts.isPending || (cohort !== null && tasks.isPending))
    return <StatusPanel state="loading" />;
  if (cohorts.isError) return <ErrorPanel error={cohorts.error} />;
  if (tasks.isError) return <ErrorPanel error={tasks.error} />;
  if (cohort === null) return <StatusPanel state="empty" />;
  const record = tasks.data?.items[0] ?? null;
  if (record === null) return <StatusPanel state="empty" />;
  const observation = record.observation;
  return (
    <section aria-label="业务成效记录" data-workspace-v7="">
      <div className="actions page-actions">
        <Link className="button" to="/B16">
          返回统计明细
        </Link>
      </div>
      <Panel title={observation.business_key}>
        <Facts
          fields={{
            统计范围: cohort.definition.name,
            统计周期: `${cohort.definition.start_at.slice(0, 10)} 至 ${cohort.definition.end_at.slice(0, 10)}`,
            适用业务: observation.eligible ? "是" : "否",
            "AI 参与": observation.entered_ai ? "是" : "否",
            业务采用: KIND_LABELS[observation.adoption],
            执行完成: observation.business_complete ? "是" : "否",
            业务认可: observation.quality_accepted ? "是" : "否",
            当前状态: statusOf(record),
            采用依据: observation.reason,
            证据引用: observation.evidence_refs.join("、"),
            来源任务: observation.source_task_ref,
          }}
        />
        {observation.run_id ? (
          <div className="actions">
            <Link
              className="button"
              to={`/R02?run=${encodeURIComponent(observation.run_id)}`}
            >
              查看原执行链路
            </Link>
          </div>
        ) : (
          <p className="caption">这条周期业务台账未关联可展开的执行链路。</p>
        )}
        <div className="section-space">
          <Pill value={statusOf(record)} />
        </div>
      </Panel>
    </section>
  );
}

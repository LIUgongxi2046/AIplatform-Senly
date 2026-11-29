import { useDeferredValue, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  EmptyState,
  Icon,
  Pagination,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { listAdoption, listAdoptionTasks, type AdoptionKind, type AdoptionTaskRecord } from "./api";

const KIND_LABELS: Record<AdoptionKind, string> = {
  UNUSED: "未使用",
  ORIGINAL: "原样采用",
  MODIFIED: "修改后采用",
  ABANDONED: "已放弃",
  REFUSED: "已拒绝",
  ASSISTED: "协助完成",
};

function statusOf(record: AdoptionTaskRecord): string {
  const observation = record.observation;
  if (observation.quality_accepted) return "业务认可";
  if (observation.business_complete) return "业务完成";
  if (observation.adoption === "ORIGINAL" || observation.adoption === "MODIFIED")
    return "已采用";
  return KIND_LABELS[observation.adoption];
}

export function AdoptionRecordsPage({ context, api, params }: ScreenProps) {
  const metric = params.get("metric") ?? "ai";
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const cohorts = useQuery({
    queryKey: resourceKey(context, "adoption-cohorts", { limit: 1 }),
    queryFn: ({ signal }) => listAdoption(api, { limit: 1 }, signal),
  });
  const cohort = cohorts.data?.items[0] ?? null;
  const enteredAi = metric === "ai" ? true : undefined;
  const tasks = useQuery({
    queryKey: resourceKey(context, "adoption-tasks", {
      cohort: cohort?.resource_id ?? null,
      entered_ai: enteredAi,
      query: deferredQuery,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listAdoptionTasks(
        api,
        cohort?.resource_id ?? "",
        {
          entered_ai: enteredAi,
          search: deferredQuery.trim() || undefined,
          cursor: page === 1 ? undefined : String((page - 1) * pageSize),
          limit: pageSize,
        },
        signal,
      ),
    enabled: cohort !== null,
  });
  if (cohorts.isPending || (cohort !== null && tasks.isLoading))
    return <StatusPanel state="loading" />;
  if (cohorts.isError) return <ErrorPanel error={cohorts.error} />;
  if (tasks.isError) return <ErrorPanel error={tasks.error} />;
  if (cohort === null) return <StatusPanel state="empty" />;
  const items = tasks.data?.items ?? [];
  const clear = () => {
    setQuery("");
    setPage(1);
  };
  return (
    <section aria-label="采用记录与支持">
      <section className="panel section-space">
        <div className="work7-table-tools">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              setPage(1);
            }}
          >
            <label className="search-field">
              <Icon name="search" />
              <input
                type="search"
                name="q"
                value={query}
                aria-label="搜索当前场景记录"
                placeholder="搜索当前场景记录"
                onChange={(event) => {
                  setQuery(event.target.value);
                  setPage(1);
                }}
              />
            </label>
            <button type="submit" className="button">
              查询
            </button>
            <button type="button" className="button" onClick={clear}>
              重置
            </button>
          </form>
          <span>{cohort.definition.name}</span>
        </div>
        {items.length === 0 ? (
          <EmptyState title="没有找到相关记录" onClear={clear} />
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">业务编号</th>
                    <th scope="col">范围 / 周期</th>
                    <th scope="col">AI 参与</th>
                    <th scope="col">采用</th>
                    <th scope="col">业务完成</th>
                    <th scope="col">业务认可</th>
                    <th scope="col">状态</th>
                    <th scope="col">证据</th>
                    <th scope="col">
                      <span className="sr-only">操作</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((record) => {
                    const observation = record.observation;
                    return (
                      <tr key={record.record_id}>
                        <td>
                          <Link
                            className="table-record"
                            to={`/H03?business=${encodeURIComponent(observation.business_key)}&metric=${encodeURIComponent(metric)}`}
                          >
                            {observation.business_key}
                          </Link>
                        </td>
                        <td>
                          {cohort.definition.start_at.slice(0, 10)} 至{" "}
                          {cohort.definition.end_at.slice(0, 10)}
                        </td>
                        <td>{observation.entered_ai ? "是" : "否"}</td>
                        <td>{KIND_LABELS[observation.adoption]}</td>
                        <td>{observation.business_complete ? "是" : "否"}</td>
                        <td>{observation.quality_accepted ? "是" : "否"}</td>
                        <td>
                          <Pill value={statusOf(record)} />
                        </td>
                        <td>{observation.evidence_refs.join("、")}</td>
                        <td>
                          {observation.run_id ? (
                            <Link
                              className="text-button"
                              to={`/R02?run=${encodeURIComponent(observation.run_id)}`}
                            >
                              查看原任务
                            </Link>
                          ) : (
                            <span className="caption">无关联任务</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pagination
              total={items.length}
              page={page}
              pageSize={pageSize}
              onPageChange={setPage}
              onPageSizeChange={(size) => {
                setPageSize(size);
                setPage(1);
              }}
            />
          </>
        )}
      </section>
    </section>
  );
}

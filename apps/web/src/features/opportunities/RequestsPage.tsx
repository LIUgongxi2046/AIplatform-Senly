import { useDeferredValue, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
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
import type { RequestStatus } from "./api";
import { listRequests, requestSummary } from "./api";
import {
  REQUEST_STATUS_LABELS,
  STATUS_FILTERS,
  recordLink,
  scopeOf,
} from "./support";

function initialStatus(params: URLSearchParams): RequestStatus | null {
  const label = params.get("state");
  if (!label || label === "全部") return null;
  const found = STATUS_FILTERS.find((item) => item.label === label);
  return found?.value ?? null;
}

export function RequestsPage({ context, api, params, workbench }: ScreenProps) {
  const navigate = useNavigate();
  const scope = scopeOf(workbench);
  const [status, setStatus] = useState<RequestStatus | null>(
    initialStatus(params),
  );
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const summary = useQuery({
    queryKey: resourceKey(context, "opportunity-request-summary", { scope }),
    queryFn: ({ signal }) => requestSummary(api, scope, signal),
  });
  const requests = useQuery({
    queryKey: resourceKey(context, "opportunity-requests", {
      scope,
      status,
      query: deferredQuery,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listRequests(
        api,
        {
          scope,
          status: status ?? undefined,
          query: deferredQuery.trim() || undefined,
          cursor: page === 1 ? undefined : String((page - 1) * pageSize),
          limit: pageSize,
        },
        signal,
      ),
  });
  const selectStatus = (label: string, value: RequestStatus | null) => {
    setStatus(value);
    setPage(1);
    navigate(
      value === null
        ? "/B01"
        : `/B01?state=${encodeURIComponent(label)}`,
    );
  };
  const clear = () => {
    setQuery("");
    selectStatus("全部", null);
  };
  if (summary.isPending || requests.isPending) return <StatusPanel state="loading" />;
  if (summary.isError) return <ErrorPanel error={summary.error} />;
  if (requests.isError) return <ErrorPanel error={requests.error} />;
  const counts = summary.data.counts;
  const total = requests.data.total;
  return (
    <section aria-label="需求管理" data-workspace-v7="">
      <div className="actions page-actions">
        <Link className="button primary" to="/B02">
          提交需求
        </Link>
      </div>
      <div className="work7-request-summary">
        {STATUS_FILTERS.map((item) => {
          const count =
            item.value === null ? summary.data.total : (counts[item.value] ?? 0);
          return (
            <button
              key={item.label}
              type="button"
              className={
                (status ?? null) === item.value
                  ? "button selected"
                  : "button"
              }
              data-state={item.value ?? "全部"}
              onClick={() => selectStatus(item.label, item.value)}
            >
              {item.label} {count}
            </button>
          );
        })}
      </div>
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
                aria-label="搜索当前明细"
                placeholder="搜索当前范围的记录"
                onChange={(event) => {
                  setQuery(event.target.value);
                  setPage(1);
                }}
              />
            </label>
            <button type="submit" className="button">
              查询
            </button>
          </form>
          <span>{total} 条记录</span>
        </div>
        {requests.data.items.length === 0 ? (
          <EmptyState title="没有找到相关记录" onClear={clear} />
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">需求 / 编号</th>
                    <th scope="col">业务入口</th>
                    <th scope="col">当前进展</th>
                    <th scope="col">处理人</th>
                    <th scope="col">计划完成</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.data.items.map((request) => {
                    const action = recordLink(request, workbench);
                    return (
                      <tr key={request.request_id}>
                        <td>
                          <Link
                            className="table-record"
                            to={`/B27?request=${encodeURIComponent(request.request_id)}`}
                          >
                            {request.title}
                          </Link>
                          <small>{request.request_number}</small>
                        </td>
                        <td>{request.system}</td>
                        <td>
                          <Pill
                            value={
                              request.status_label ||
                              REQUEST_STATUS_LABELS[request.status]
                            }
                          />
                        </td>
                        <td>{request.assignee_name ?? "待分配"}</td>
                        <td>{request.due_date}</td>
                        <td>
                          <Link className="text-button" to={action.to}>
                            {action.label}
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pagination
              total={total}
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

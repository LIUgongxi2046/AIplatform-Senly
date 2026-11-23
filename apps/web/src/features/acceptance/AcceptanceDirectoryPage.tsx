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
import type { AcceptanceState } from "./api";
import { listAcceptances } from "./api";
import { ACCEPTANCE_STATE_LABELS } from "./support";

const STATUS_FILTERS: ReadonlyArray<{
  label: string;
  value: AcceptanceState | null;
}> = [
  { label: "全部", value: null },
  { label: "草稿", value: "Draft" },
  { label: "已通过", value: "Passed" },
  { label: "待复核", value: "ReviewPending" },
];

function initialStatus(params: URLSearchParams): AcceptanceState | null {
  const label = params.get("state");
  if (!label || label === "全部") return null;
  const found = STATUS_FILTERS.find((item) => item.label === label);
  return found?.value ?? null;
}

export function AcceptanceDirectoryPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const [status, setStatus] = useState<AcceptanceState | null>(
    initialStatus(params),
  );
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const acceptances = useQuery({
    queryKey: resourceKey(context, "acceptance-list", {
      status,
      query: deferredQuery,
      page,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listAcceptances(
        api,
        {
          state: status ?? undefined,
          query: deferredQuery.trim() || undefined,
          cursor: page === 1 ? undefined : String((page - 1) * pageSize),
          limit: pageSize,
        },
        signal,
      ),
  });
  const selectStatus = (label: string, value: AcceptanceState | null) => {
    setStatus(value);
    setPage(1);
    navigate(value === null ? "/B11" : `/B11?state=${encodeURIComponent(label)}`);
  };
  if (acceptances.isPending) return <StatusPanel state="loading" />;
  if (acceptances.isError) return <ErrorPanel error={acceptances.error} />;
  const items = acceptances.data.items;
  return (
    <section aria-label="独立验收">
      <div className="page-actions">
        <Link className="button primary" to="/B12">
          选择场景后登记
        </Link>
      </div>
      <div className="work7-request-summary">
        {STATUS_FILTERS.map((item) => (
          <button
            key={item.label}
            type="button"
            className={status === item.value ? "button selected" : "button"}
            onClick={() => selectStatus(item.label, item.value)}
          >
            {item.label}
          </button>
        ))}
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
          </form>
        </div>
        {items.length === 0 ? (
          <EmptyState
            title="没有找到相关记录"
            onClear={() => {
              setQuery("");
              selectStatus("全部", null);
            }}
          />
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">验收记录 / 编号</th>
                    <th scope="col">批准范围</th>
                    <th scope="col">关联场景</th>
                    <th scope="col">负责人</th>
                    <th scope="col">固定任务数</th>
                    <th scope="col">原状态</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr key={item.acceptance_id}>
                      <td>
                        <Link
                          className="table-record"
                          to={`/B13?scene=${encodeURIComponent(item.scene_id)}&acceptance=${encodeURIComponent(item.acceptance_id)}`}
                        >
                          {item.name}
                        </Link>
                        <small>{item.acceptance_id.slice(0, 8)}</small>
                      </td>
                      <td>{item.approved_scope}</td>
                      <td>{item.scene_title}</td>
                      <td>{item.owner_name}</td>
                      <td>{item.fixed_count}</td>
                      <td>
                        <Pill
                          value={
                            item.state_label ||
                            ACCEPTANCE_STATE_LABELS[item.state as AcceptanceState]
                          }
                        />
                      </td>
                      <td>
                        <Link
                          className="text-button"
                          to={`/B13?scene=${encodeURIComponent(item.scene_id)}&acceptance=${encodeURIComponent(item.acceptance_id)}`}
                        >
                          查看记录
                        </Link>
                      </td>
                    </tr>
                  ))}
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

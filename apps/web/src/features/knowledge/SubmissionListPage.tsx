import { useState } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import { listReviewQueue, listSubmissions } from "./api";
import {
  AccessBand,
  formatMoment,
  K7,
  submissionStatusLabel,
  useLoad,
} from "./common";

const tabs: [string, string | null][] = [
  ["全部", null],
  ["审核中", "pending"],
  ["已入库", "approved"],
  ["退回修改", "returned"],
  ["已撤回", "withdrawn"],
];

const pageSize = 8;

function pager(
  total: string,
  page: number,
  previous: () => void,
  next: (() => void) | null,
) {
  const size = BigInt(pageSize);
  const pages = total === "0" ? 1n : (BigInt(total) + size - 1n) / size;
  return (
    <div className="table-footer k7-pager">
      <span>共 {total} 条</span>
      <div>
        <button
          type="button"
          className="button"
          disabled={page === 1}
          onClick={previous}
        >
          上一页
        </button>
        <span>
          {page} / {pages.toString()}
        </span>
        <button
          type="button"
          className="button"
          disabled={next === null}
          onClick={next ?? undefined}
        >
          下一页
        </button>
      </div>
    </div>
  );
}

function SubmissionList({
  api,
  params,
  navigation,
  review,
}: ScreenProps & { review: boolean }) {
  const [active, setActive] = useState(
    () =>
      tabs.find(([, status]) => status === params.get("status"))?.[0] ?? "全部",
  );
  const [draftQuery, setDraftQuery] = useState(() => params.get("q") ?? "");
  const [query, setQuery] = useState(() => draftQuery.trim());
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const cursor = cursors.at(-1) ?? null;
  const submissions = useLoad(
    (signal) => {
      const load = review ? listReviewQueue : listSubmissions;
      return load(api, signal, {
        status: tabs.find(([label]) => label === active)?.[1] ?? null,
        query: query || null,
        cursor,
        limit: pageSize,
      });
    },
    [api, active, query, cursor, review],
  );

  const heading = (
    <PageHead
      title={review ? "企业知识审核" : "我的上报"}
      breadcrumb={navigation?.breadcrumb}
      actions={
        review ? (
          <ActionLink href="#K16" label="查阅企业知识" />
        ) : (
          <ActionLink href="#K01" label="返回我的知识" />
        )
      }
    />
  );

  if (submissions.status === "loading")
    return (
      <K7>
        {heading}
        <StatusPanel state="loading" />
      </K7>
    );
  if (submissions.status === "error")
    return (
      <K7>
        {heading}
        <ErrorPanel error={submissions.error} />
        {submissions.error instanceof ApiError &&
          submissions.error.status === 410 && (
            <button
              type="button"
              className="button"
              onClick={() => setCursors([null])}
            >
              重新读取第一页
            </button>
          )}
      </K7>
    );
  const data = submissions.data;
  const nextCursor = data.next_cursor;
  const rows = data.items;

  return (
    <K7>
      {heading}
      <AccessBand
        icon={<Icon name={review ? "shield-check" : "lock-keyhole"} />}
        title={review ? "陈嘉宁 · 知识审核人" : "当前员工 · 广东运营中心"}
        detail={
          review
            ? "逐版本核对正文、来源与查阅范围；已处理记录保留原决定"
            : "个人知识仅本人编辑 · 上报版本由审核人复核 · 企业知识按授权查阅"
        }
        pill={<Pill value={review ? "企业入库权限" : "企业正文只读"} />}
      />
      <div className="metric-grid k7-metrics">
        {[
          ["待审核", data.summary.pending, "按提交版本处理"],
          ["已入库", data.summary.published, "可追溯企业版本"],
          ["退回修改", data.summary.returned, "保留原审核意见"],
          ["全部上报", data.summary.total, "包含撤回与历史版本"],
        ].map(([label, value, detail]) => (
          <button
            key={String(label)}
            type="button"
            className="metric k7-metric"
            onClick={() => {
              setActive(
                String(label) === "待审核"
                  ? "审核中"
                  : String(label) === "已入库"
                    ? "已入库"
                    : String(label) === "退回修改"
                      ? "退回修改"
                      : "全部",
              );
              setCursors([null]);
            }}
          >
            <span className="metric-label">
              {label}
              <span aria-hidden="true">↗</span>
            </span>
            <strong className="metric-number">{value}</strong>
            <small>{detail}</small>
          </button>
        ))}
      </div>
      <div className="toolbar k7-toolbar">
        <div className="filter-tabs" aria-label="记录状态">
          {tabs.map(([label]) => (
            <button
              key={label}
              type="button"
              className={`tab${active === label ? " active" : ""}`}
              aria-pressed={active === label}
              onClick={() => {
                setActive(label);
                setCursors([null]);
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <form
          className="k7-search"
          onSubmit={(event) => {
            event.preventDefault();
            setQuery(draftQuery.trim());
            setCursors([null]);
          }}
        >
          <label className="search-field">
            <Icon name="search" />
            <input
              type="search"
              aria-label="搜索当前知识记录"
              placeholder="搜索标题、标签或编号"
              value={draftQuery}
              maxLength={200}
              onChange={(event) => setDraftQuery(event.target.value)}
            />
          </label>
          <button type="submit" className="button">
            查询
          </button>
          <button
            type="button"
            className="button"
            onClick={() => {
              setQuery("");
              setDraftQuery("");
              setActive("全部");
              setCursors([null]);
            }}
          >
            重置
          </button>
        </form>
      </div>
      <section className="panel">
        <div className="table-wrap k7-table">
          <table>
            <thead>
              <tr>
                <th scope="col">上报知识</th>
                <th scope="col">提交人 / 归属</th>
                <th scope="col">建议查阅范围</th>
                <th scope="col">进度</th>
                <th scope="col">提交时间</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={6}>
                    <div className="k7-empty">
                      当前范围没有记录，请调整筛选条件。
                    </div>
                  </td>
                </tr>
              ) : (
                rows.map((submission) => (
                  <tr key={submission.submission_id}>
                    <td>
                      <a
                        className="table-record"
                        href={`#${review ? "K21" : "K18"}?submission=${encodeURIComponent(submission.submission_id)}`}
                      >
                        {submission.title}
                      </a>
                      <small className="k7-cell-meta">
                        {submission.submission_id} · r
                        {submission.snapshot_version}
                      </small>
                    </td>
                    <td>
                      {submission.submitted_by_name}
                      <small className="k7-cell-meta">
                        {submission.department_label}
                      </small>
                    </td>
                    <td>{submission.audience}</td>
                    <td>
                      <Pill value={submissionStatusLabel(submission.status)} />
                    </td>
                    <td>{formatMoment(submission.submitted_at)}</td>
                    <td>
                      <a
                        className="text-button"
                        href={`#${review ? "K21" : "K18"}?submission=${encodeURIComponent(submission.submission_id)}`}
                      >
                        {review && submission.status === "pending"
                          ? "开始审核"
                          : "查看记录"}
                      </a>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        {pager(
          data.total_count,
          cursors.length,
          () => setCursors(cursors.slice(0, -1)),
          nextCursor === null
            ? null
            : () => setCursors([...cursors, nextCursor]),
        )}
      </section>
    </K7>
  );
}

export function MySubmissionsPage(props: ScreenProps) {
  return (
    <SubmissionList key={props.params.toString()} {...props} review={false} />
  );
}

export function ReviewQueuePage(props: ScreenProps) {
  return <SubmissionList key={props.params.toString()} {...props} review />;
}

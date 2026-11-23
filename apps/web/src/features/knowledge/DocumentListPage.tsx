import { useState } from "react";
import type { ChangeEvent, ReactNode } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import type { DocumentStatus, DocumentView } from "./api";
import {
  addFavorite,
  createDocument,
  listDocuments,
  listSubmissions,
  removeFavorite,
} from "./api";
import {
  AccessBand,
  formatMoment,
  K7,
  newKey,
  openScreen,
  submissionStatusLabel,
  useLoad,
} from "./common";

const statusFilters: [string, DocumentStatus | null][] = [
  ["全部", null],
  ["个人草稿", "Draft"],
  ["审核中", "Submitted"],
  ["退回修改", "Rejected"],
  ["已入库", "Published"],
  ["已撤回", "Revoked"],
];

function metricLinks(
  items: [string, number, string, Record<string, string>, string][],
) {
  return (
    <div className="metric-grid k7-metrics">
      {items.map(([label, value, target, values, detail]) => {
        const search = new URLSearchParams(values).toString();
        return (
          <a
            key={label}
            className="metric k7-metric"
            href={`#${target}${search ? "?" + search : ""}`}
            aria-label={`查看${label}明细`}
          >
            <span className="metric-label">
              {label}
              <span aria-hidden="true">↗</span>
            </span>
            <strong className="metric-number">{value}</strong>
            <small>{detail}</small>
          </a>
        );
      })}
    </div>
  );
}

function pager(
  total: number,
  page: number,
  setPage: (value: number) => void,
  pageSize: number,
) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="table-footer k7-pager">
      <span>共 {total} 条</span>
      <div>
        <button
          type="button"
          className="button"
          disabled={page === 1}
          onClick={() => setPage(page - 1)}
        >
          上一页
        </button>
        <span>
          {page} / {pages}
        </span>
        <button
          type="button"
          className="button"
          disabled={page === pages}
          onClick={() => setPage(page + 1)}
        >
          下一页
        </button>
      </div>
    </div>
  );
}

function toolbar(
  active: string,
  onActive: (value: string) => void,
  query: string,
  onQuery: (value: string) => void,
  categories: string[],
  category: string,
  onCategory: (value: string) => void,
  extra?: ReactNode,
) {
  return (
    <div className="toolbar k7-toolbar">
      <div className="filter-tabs" aria-label="记录状态">
        {statusFilters.map(([label]) => (
          <button
            key={label}
            type="button"
            className={`tab${active === label ? " active" : ""}`}
            data-k7-filter={label}
            aria-pressed={active === label}
            onClick={() => onActive(label)}
          >
            {label}
          </button>
        ))}
      </div>
      <form
        className="k7-search"
        onSubmit={(event) => {
          event.preventDefault();
          onQuery(query.trim());
        }}
      >
        <label className="search-field">
          <Icon name="search" />
          <input
            name="query"
            type="search"
            aria-label="搜索当前知识记录"
            placeholder="搜索标题、标签或编号"
            value={query}
            onChange={(event) => onQuery(event.target.value)}
          />
        </label>
        {categories.length > 0 && (
          <label className="sr-only" htmlFor="k7-category">
            知识主题
          </label>
        )}
        {categories.length > 0 && (
          <select
            id="k7-category"
            name="category"
            aria-label="知识主题"
            value={category}
            onChange={(event) => onCategory(event.target.value)}
          >
            <option value="">全部主题</option>
            {categories.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        )}
        <button type="submit" className="button">
          查询
        </button>
        {extra}
      </form>
    </div>
  );
}

export function MineKnowledgePage({ api }: ScreenProps) {
  const [active, setActive] = useState("全部");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const pageSize = 8;
  const documents = useLoad(
    (signal) =>
      Promise.all([
        listDocuments(api, signal, {
          scope: "PERSONAL",
          status: statusFilters.find(([label]) => label === active)?.[1] ?? null,
          category: category || null,
          query: query || null,
          limit: 100,
        }),
        listSubmissions(api, signal, { limit: 100 }),
      ]),
    [api, active, category, query, refresh],
  );

  if (documents.status === "loading") return <StatusPanel state="loading" />;
  if (documents.status === "error") return <ErrorPanel error={documents.error} />;

  const [pageData, submissions] = documents.data;
  const pages = Math.max(1, Math.ceil(pageData.items.length / pageSize));
  const current = Math.min(page, pages);
  const rows = pageData.items.slice((current - 1) * pageSize, current * pageSize);
  const categories = [...new Set(pageData.items.map((item) => item.category))];

  async function importMarkdown(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const body = await file.text();
    await createDocument(
      api,
      {
        scope: "PERSONAL",
        title: file.name.replace(/\.(md|txt)$/i, ""),
        category: "岗位协作",
        body,
        folder: "导入资料",
        tags: ["导入"],
        source_name: file.name,
        source_version: "v1.0",
        source_locator: "全文",
      },
      newKey("knowledge-import"),
      new AbortController().signal,
    );
    setRefresh((value) => value + 1);
  }

  return (
    <K7>
      <PageHead
        title="我的知识"
        actions={
          <>
            <label className="button k7-import-label">
              <Icon name="upload" />
              导入 Markdown
              <input
                type="file"
                data-k7-import
                accept=".md,.txt,text/markdown,text/plain"
                hidden
                onChange={importMarkdown}
              />
            </label>
            <button
              type="button"
              className="button primary"
              onClick={() => openScreen("K17", { new: "1" })}
            >
              新建知识
            </button>
          </>
        }
      />
      <AccessBand
        icon={<Icon name="lock-keyhole" />}
        title="当前员工 · 广东运营中心"
        detail="个人知识仅本人编辑 · 上报版本由审核人复核 · 企业知识按授权查阅"
        pill={<Pill value="企业正文只读" />}
      />
      {metricLinks([
        ["我的知识", pageData.summary.total, "K01", { status: "all" }, "仅本人可见"],
        ["审核中", submissions.summary.pending, "K15", { status: "pending" }, "查看固定上报版本"],
        ["退回修改", submissions.summary.returned, "K15", { status: "returned" }, "查看审核意见"],
        ["已入库", submissions.summary.published, "K15", { status: "approved" }, "查看发布版本"],
      ])}
      {toolbar(
        active,
        (value) => {
          setActive(value);
          setPage(1);
        },
        query,
        (value) => {
          setQuery(value);
          setPage(1);
        },
        categories,
        category,
        (value) => {
          setCategory(value);
          setPage(1);
        },
      )}
      <section className="panel">
        <div className="table-wrap k7-table">
          <table>
            <thead>
              <tr>
                <th scope="col">知识与标签</th>
                <th scope="col">主题 / 归属</th>
                <th scope="col">个人版本</th>
                <th scope="col">上报进度</th>
                <th scope="col">最近编辑</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={6}>
                    <div className="k7-empty">还没有这类个人知识，可新建一份工作笔记。</div>
                  </td>
                </tr>
              ) : (
                rows.map((document) => {
                  const submission = submissions.items.find(
                    (item) => item.doc_id === document.doc_id,
                  );
                  return (
                    <tr key={document.doc_id}>
                      <td>
                        <a
                          className="table-record"
                          href={`#K17?personal=${encodeURIComponent(document.doc_id)}`}
                        >
                          {document.title}
                        </a>
                        <small className="k7-cell-meta">
                          {document.doc_id} · {document.tags.join(", ")}
                        </small>
                      </td>
                      <td>
                        {document.category}
                        <small className="k7-cell-meta">{document.department_label}</small>
                      </td>
                      <td>r{document.doc_version}</td>
                      <td>
                        {submission ? (
                          <Pill value={submissionStatusLabel(submission.status)} />
                        ) : (
                          <Pill value="个人草稿" />
                        )}
                      </td>
                      <td>{formatMoment(document.updated_at)}</td>
                      <td>
                        <div className="k7-row-actions">
                          <a
                            className="text-button"
                            href={`#K17?personal=${encodeURIComponent(document.doc_id)}`}
                          >
                            编辑
                          </a>
                          {submission ? (
                            <a
                              className="text-button"
                              href={`#K18?submission=${encodeURIComponent(submission.submission_id)}`}
                            >
                              上报记录
                            </a>
                          ) : (
                            <button
                              type="button"
                              className="text-button"
                              onClick={() =>
                                openScreen("K17", {
                                  personal: document.doc_id,
                                  submit: "1",
                                })
                              }
                            >
                              上报
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        {pager(pageData.items.length, current, setPage, pageSize)}
      </section>
    </K7>
  );
}

export function EnterpriseKnowledgePage({ api }: ScreenProps) {
  const [active, setActive] = useState("全部");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const pageSize = 8;
  const documents = useLoad(
    (signal) =>
      Promise.all([
        listDocuments(api, signal, { scope: "ENTERPRISE", query: query || null, limit: 100 }),
        listDocuments(api, signal, { scope: "ENTERPRISE", favorites: true, limit: 100 }),
        listDocuments(api, signal, { scope: "ENTERPRISE", contributed: true, limit: 100 }),
        listSubmissions(api, signal, { limit: 100 }),
      ]),
    [api, query, refresh],
  );

  if (documents.status === "loading") return <StatusPanel state="loading" />;
  if (documents.status === "error") return <ErrorPanel error={documents.error} />;
  const [all, favorites, contributed, submissions] = documents.data;
  const filtered =
    active === "我的收藏"
      ? favorites.items
      : active === "我的贡献"
        ? contributed.items
        : all.items;
  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const current = Math.min(page, pages);
  const rows = filtered.slice((current - 1) * pageSize, current * pageSize);

  async function toggleFavorite(document: DocumentView) {
    const favorite = favorites.items.some((item) => item.doc_id === document.doc_id);
    if (favorite) await removeFavorite(api, document.doc_id, new AbortController().signal);
    else await addFavorite(api, document.doc_id, new AbortController().signal);
    setRefresh((value) => value + 1);
  }

  return (
    <K7>
      <PageHead
        title="企业知识"
        actions={<ActionLink href="#K15" label="我的上报" />}
      />
      <AccessBand
        icon={<Icon name="book-open" />}
        title="当前员工 · 已授权企业资料"
        detail="查阅已发布版本，草稿和个人笔记不进入本目录"
        pill={<Pill value="只读查阅" />}
      />
      {metricLinks([
        ["可查阅资料", all.summary.total, "K16", { status: "all" }, "当前部门、分类与搜索范围"],
        ["我的收藏", favorites.items.length, "K16", { status: "bookmarked" }, "当前范围内的收藏资料"],
        ["我的贡献", contributed.items.length, "K16", { status: "contributed" }, "当前范围内已入库的上报"],
        ["我的上报", submissions.summary.total, "K15", { status: "all" }, "追踪审核与入库"],
      ])}
      <div className="toolbar k7-toolbar k9-enterprise-toolbar">
        <div className="filter-tabs" aria-label="记录状态">
          {["全部", "我的收藏", "我的贡献"].map((label) => (
            <button
              key={label}
              type="button"
              className={`tab${active === label ? " active" : ""}`}
              aria-pressed={active === label}
              onClick={() => {
                setActive(label);
                setPage(1);
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <label className="search-field">
          <Icon name="search" />
          <input
            type="search"
            aria-label="搜索当前知识记录"
            placeholder="搜索标题、标签或编号"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setPage(1);
            }}
          />
        </label>
      </div>
      <section className="panel k9-enterprise-table">
        <div className="table-wrap k7-table">
          <table>
            <thead>
              <tr>
                <th scope="col">企业知识</th>
                <th scope="col">业务分类</th>
                <th scope="col">部门 / 保密等级</th>
                <th scope="col">发布版本</th>
                <th scope="col">责任人与查阅范围</th>
                <th scope="col">生效期</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={7}>
                    <div className="k7-empty">
                      当前范围没有记录，请调整部门、业务分类或搜索条件。
                    </div>
                  </td>
                </tr>
              ) : (
                rows.map((document) => {
                  const favorite = favorites.items.some(
                    (item) => item.doc_id === document.doc_id,
                  );
                  return (
                    <tr key={document.doc_id}>
                      <td>
                        <a
                          className="table-record"
                          href={`#K19?document=${encodeURIComponent(document.doc_id)}`}
                        >
                          {document.title}
                        </a>
                        <small className="k7-cell-meta">{document.doc_id}</small>
                      </td>
                      <td>{document.category}</td>
                      <td>
                        {document.department_label}
                        <small className="k7-cell-meta">{document.classification}</small>
                      </td>
                      <td>
                        <Pill value={`r${document.published_version ?? document.doc_version}`} />
                      </td>
                      <td>
                        {document.owner_name}
                        <small className="k7-cell-meta">{document.allowed_roles}</small>
                      </td>
                      <td>
                        {formatMoment(document.valid_from)}
                        <small className="k7-cell-meta">
                          至 {formatMoment(document.valid_until)}
                        </small>
                      </td>
                      <td>
                        <div className="k7-row-actions">
                          <a
                            className="text-button"
                            href={`#K19?document=${encodeURIComponent(document.doc_id)}`}
                          >
                            查阅
                          </a>
                          <button
                            type="button"
                            className="text-button"
                            onClick={() => void toggleFavorite(document)}
                          >
                            {favorite ? "取消收藏" : "收藏"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        {pager(filtered.length, current, setPage, pageSize)}
      </section>
    </K7>
  );
}

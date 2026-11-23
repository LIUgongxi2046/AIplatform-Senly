import { useEffect, useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Icon, ModuleIcon } from "../../components/screen";
import { searchConversation, type SearchHit } from "./api";

const PAGE_SIZE = 12;

interface PageIndexItem {
  screen_id: string;
  page_name: string;
  module: string;
}

const pageIndex: PageIndexItem[] = [
  { screen_id: "H01", page_name: "业务工作台", module: "工作空间" },
  { screen_id: "W02", page_name: "对话", module: "工作空间" },
  { screen_id: "W03", page_name: "知识回答", module: "工作空间" },
  { screen_id: "W04", page_name: "引用原文", module: "工作空间" },
  { screen_id: "W05", page_name: "服务转交", module: "工作空间" },
  { screen_id: "W01", page_name: "我的任务", module: "工作空间" },
  { screen_id: "W12", page_name: "成果文件", module: "工作空间" },
  { screen_id: "K01", page_name: "知识空间", module: "知识管理" },
  { screen_id: "K10", page_name: "检索测试", module: "知识管理" },
  { screen_id: "K13", page_name: "多轮检索轨迹", module: "知识管理" },
  { screen_id: "A01", page_name: "智能体中心", module: "智能体中心" },
  { screen_id: "B01", page_name: "我的需求", module: "需求与价值" },
];

const commonIds = ["H01", "W02", "W03", "K10", "K13", "A01"];

function hitIcon(kind: SearchHit["kind"]) {
  if (kind === "Knowledge") return <Icon name="book-open" alt="" />;
  if (kind === "Retrieval") return <Icon name="search" alt="" />;
  if (kind === "Handoff") return <Icon name="users" alt="" />;
  return <Icon name="message-square" alt="" />;
}

export default function SearchPage({ api, context }: ScreenProps) {
  const [term, setTerm] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => {
    setPage(1);
  }, [term]);
  const business = useQuery({
    queryKey: resourceKey(context, "chat-search", { term }),
    queryFn: ({ signal }) => searchConversation(api, term, signal),
    enabled: term.trim().length > 0,
  });
  const normalized = term.trim().toLowerCase();
  const pageHits = (normalized
    ? pageIndex.filter((screen) =>
        `${screen.screen_id} ${screen.page_name} ${screen.module}`
          .toLowerCase()
          .includes(normalized),
      )
    : pageIndex.filter((screen) => commonIds.includes(screen.screen_id))
  )
    .sort((left, right) => {
      const rank = (value: PageIndexItem) => {
        const name = value.page_name.toLowerCase();
        return name === normalized ? 0 : name.includes(normalized) ? 1 : 2;
      };
      return rank(left) - rank(right);
    })
    .map((screen) => ({
      key: `page:${screen.screen_id}`,
      kind: "Page",
      title: screen.page_name,
      detail: screen.module,
      href: `/${screen.screen_id}`,
      icon: <ModuleIcon screenId={screen.screen_id} />,
    }));
  const businessHits = (business.data?.items ?? []).map((hit) => ({
    key: `${hit.kind}:${hit.object_id}`,
    kind: hit.kind,
    title: hit.title,
    detail: hit.detail,
    href: hit.href,
    icon: hitIcon(hit.kind),
  }));
  const results = [...pageHits, ...businessHits];
  const pageCount = Math.max(1, Math.ceil(results.length / PAGE_SIZE));
  const current = Math.min(page, pageCount);
  const visible = results.slice(
    (current - 1) * PAGE_SIZE,
    current * PAGE_SIZE,
  );
  return (
    <section aria-label="全局搜索">
      <label className="search-field large-search">
        <Icon name="search" alt="" />
        <input
          id="full-search"
          type="search"
          aria-label="全局搜索"
          placeholder="搜索应用、知识、任务与功能"
          value={term}
          maxLength={200}
          onChange={(event) => setTerm(event.target.value)}
          autoFocus
        />
      </label>
      {business.isError && <ErrorPanel error={business.error} />}
      {business.isFetching && <StatusPanel state="loading" />}
      <div id="full-results">
        <div className="search-results">
          <p className="caption">
            {normalized ? `${results.length} 项结果` : "常用功能"}
          </p>
          {visible.length === 0 ? (
            <p className="caption">没有找到相关内容，请调整关键词。</p>
          ) : (
            visible.map((item) => (
              <Link className="search-result" key={item.key} to={item.href}>
                {item.icon}
                <span>
                  {item.title}
                  <small>
                    {item.kind === "Page"
                      ? item.detail
                      : `${item.kind} · ${item.detail}`}
                  </small>
                </span>
                <span>→</span>
              </Link>
            ))
          )}
        </div>
      </div>
      {pageCount > 1 && (
        <div className="table-footer">
          <span>
            {current} / {pageCount}
          </span>
          <div>
            <button
              className="button"
              type="button"
              aria-label="上一页"
              disabled={current === 1}
              onClick={() => setPage(current - 1)}
            >
              上一页
            </button>
            <button
              className="button"
              type="button"
              aria-label="下一页"
              disabled={current === pageCount}
              onClick={() => setPage(current + 1)}
            >
              下一页
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

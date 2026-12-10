import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { organizationName, resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  Facts,
  Icon,
  Panel,
  RelatedRecords,
} from "../../components/screen";
import {
  downloadReferenceUrl,
  getThread,
  listRetrievals,
  readReference,
  type Citation,
} from "./api";

function citationFrom(
  messages: { citations: Citation[] }[],
  retrievalCitations: Citation[],
): Citation | null {
  for (const message of [...messages].reverse()) {
    const citation = message.citations[0];
    if (citation) return citation;
  }
  return retrievalCitations[0] ?? null;
}

export default function ReferencePage({ api, context, params }: ScreenProps) {
  const referenceId = params.get("reference");
  const threadId = params.get("thread");
  const detail = useQuery({
    queryKey: resourceKey(context, "chat-reference-thread", {
      thread: threadId,
    }),
    queryFn: ({ signal }) => getThread(api, threadId!, signal),
    enabled: referenceId === null && threadId !== null,
  });
  const retrievalPage = useQuery({
    queryKey: resourceKey(context, "chat-reference-retrievals", {
      thread: threadId,
    }),
    queryFn: ({ signal }) =>
      listRetrievals(api, signal, { thread_id: threadId, limit: 20 }),
    enabled: referenceId === null && threadId !== null,
  });
  const resolved = referenceId
    ? null
    : citationFrom(
        detail.data?.messages ?? [],
        retrievalPage.data?.items.flatMap((item) => item.citations) ?? [],
      );
  const resolvedId = referenceId ?? resolved?.reference_id ?? null;
  const reference = useQuery({
    queryKey: resourceKey(context, "chat-reference", {
      reference: resolvedId,
    }),
    queryFn: ({ signal }) => readReference(api, resolvedId!, signal),
    enabled: resolvedId !== null,
  });
  if (referenceId === null && threadId === null && resolvedId === null)
    return (
      <StatusPanel state="empty">
        <p>缺少引用编号，请从知识回答打开引用</p>
        <Link to="/W03">返回知识回答</Link>
      </StatusPanel>
    );
  if (
    reference.isLoading ||
    (resolvedId === null && (detail.isLoading || retrievalPage.isLoading))
  )
    return <StatusPanel state="loading" />;
  if (detail.isError && referenceId === null)
    return <ErrorPanel error={detail.error} />;
  if (retrievalPage.isError && referenceId === null)
    return <ErrorPanel error={retrievalPage.error} />;
  if (reference.isError) return <ErrorPanel error={reference.error} />;
  if (!reference.data)
    return (
      <StatusPanel state="empty">
        <p>当前会话没有可读取的引用</p>
        <Link to="/W03">返回知识回答</Link>
      </StatusPanel>
    );
  const document = reference.data;
  return (
    <section aria-label="引用原文">
      <div className="page-head">
        <div className="title-group heading-with-path">
          <h1>{document.title}</h1>
          <p className="page-breadcrumb">
            引用原文 · 固定版本 v{document.doc_version}
          </p>
        </div>
        <div className="actions">
          <Link
            className="button"
            to={
              threadId
                ? `/W03?thread=${encodeURIComponent(threadId)}`
                : "/W03"
            }
          >
            返回知识回答
          </Link>
          {document.download_available && (
            <a
              className="button primary"
              href={downloadReferenceUrl(document.reference_id)}
            >
              下载原文
            </a>
          )}
        </div>
      </div>
      <div className="grid-two">
        <Panel title="正文">
          <article className="document-paper">
            <span className="document-tag">内部资料</span>
            <h2>{document.title}</h2>
            <h3>
              {document.section_path.length > 0
                ? document.section_path.join(" / ")
                : "发布正文"}
            </h3>
            <p className="message-body">{document.body}</p>
            <p>引用位置：{document.locator_label}。</p>
            <div className="document-source">
              <Icon name="file-text" alt="" />
              <span>
                {document.source_name} · {document.source_version} ·{" "}
                {document.source_locator}
              </span>
            </div>
          </article>
        </Panel>
        <aside>
          <Panel title="资料信息">
            <Facts
              fields={[
                { name: "文档版本", value: `v${document.doc_version}` },
                {
                  name: "章节",
                  value:
                    document.section_path.length > 0
                      ? document.section_path.join(" / ")
                      : "发布正文",
                },
                {
                  name: "生效范围",
                  value: `${organizationName(context, document.organization_id)} · ${document.category}`,
                },
                {
                  name: "生效日期",
                  value: document.effective_from
                    ? new Date(document.effective_from).toLocaleDateString(
                        "zh-CN",
                      )
                    : "未设置起点",
                },
                {
                  name: "来源",
                  value: `${document.source_name} / ${document.source_version}`,
                },
                { name: "引用摘要", value: document.excerpt },
                { name: "ACL版本", value: document.acl_version },
              ]}
            />
          </Panel>
          <div className="section-space">
            <Panel title="相关记录">
              <RelatedRecords
                items={[
                  { id: "W03", label: "知识回答", href: "/W03" },
                  { id: "W01", label: "我的任务", href: "/W01" },
                  { id: "H01", label: "业务工作台", href: "/H01" },
                ]}
              />
            </Panel>
          </div>
        </aside>
      </div>
    </section>
  );
}

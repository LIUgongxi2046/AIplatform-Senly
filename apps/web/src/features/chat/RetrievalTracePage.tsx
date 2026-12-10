import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { organizationName, resourceKey, type ViewContext } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Facts, Panel, Pill } from "../../components/screen";
import { getRetrieval, listRetrievals, type Retrieval } from "./api";

const statusText: Record<string, string> = {
  Waiting: "等待检索",
  Completed: "检索完成",
  NoEvidence: "没有证据",
  AccessDenied: "访问受限",
  Conflict: "来源冲突",
  Cancelled: "已取消",
  Failed: "检索失败",
};

function traceDetail(retrieval: Retrieval, context: ViewContext) {
  return (
    <>
      <Facts
        fields={[
          { name: "文档", value: retrieval.document_id ?? "当前知识范围" },
          {
            name: "版本",
            value: retrieval.requested_version ?? "当前发布版本",
          },
          { name: "岗位", value: retrieval.principal_id },
          { name: "组织范围", value: organizationName(context, retrieval.organization_id) },
          {
            name: "时间",
            value: new Date(retrieval.created_at).toLocaleString("zh-CN"),
          },
          { name: "检索Profile", value: retrieval.profile_version },
        ]}
      />
      <ol className="timeline">
        {retrieval.steps.map((step, index) => (
          <li key={`${step.name}:${step.at}`}>
            <span className="timeline-dot">{index + 1}</span>
            <div>
              <div className="timeline-title">
                <strong>{step.name}</strong>
                <time>{new Date(step.at).toLocaleTimeString("zh-CN")}</time>
              </div>
              <p>{step.detail}</p>
            </div>
          </li>
        ))}
      </ol>
      {retrieval.results.map((item) => (
        <div className="studio-row" key={item.reference_id}>
          <div>
            <strong>{item.title}</strong>
            <p className="caption">
              {item.locator_label} · v{item.doc_version}
            </p>
          </div>
          <Link
            className="text-button"
            to={`/W04?reference=${encodeURIComponent(item.reference_id)}`}
          >
            查看引用
          </Link>
        </div>
      ))}
      {retrieval.results.length === 0 && (
        <p className="caption">
          {retrieval.answer ?? "本次检索没有返回有效片段。"}
        </p>
      )}
    </>
  );
}

export default function RetrievalTracePage({
  api,
  context,
  params,
}: ScreenProps) {
  const documentId = params.get("document");
  const selectedId = params.get("retrieval");
  const project = params.get("project");
  const page = useQuery({
    queryKey: resourceKey(context, "chat-retrieval-trace", {
      document: documentId,
    }),
    queryFn: ({ signal }) =>
      listRetrievals(api, signal, { document_id: documentId, limit: 20 }),
  });
  const single = useQuery({
    queryKey: resourceKey(context, "chat-retrieval-trace-single", {
      retrieval: selectedId,
    }),
    queryFn: ({ signal }) => getRetrieval(api, selectedId!, signal),
    enabled: selectedId !== null,
  });
  if (page.isPending || (selectedId !== null && single.isLoading))
    return <StatusPanel state="loading" />;
  if (page.isError) return <ErrorPanel error={page.error} />;
  if (single.isError) return <ErrorPanel error={single.error} />;
  const merged = new Map<string, Retrieval>();
  for (const item of page.data?.items ?? []) merged.set(item.retrieval_id, item);
  if (single.data) merged.set(single.data.retrieval_id, single.data);
  const items = [...merged.values()];
  const selected =
    items.find((item) => item.retrieval_id === selectedId) ?? items[0];
  return (
    <section aria-label="多轮检索轨迹">
      <div className="page-head">
        <div className="title-group">
          <h1>项目检索记录</h1>
          <p className="page-breadcrumb">
            {project ? `${project} · ` : ""}
            保留检索轮次、来源版本、步骤与引用片段
          </p>
        </div>
        <div className="actions">
          <Link
            className="button"
            to={
              project
                ? `/K10?project=${encodeURIComponent(project)}${
                    documentId
                      ? `&document=${encodeURIComponent(documentId)}`
                      : ""
                  }`
                : "/K10"
            }
          >
            运行新的检索
          </Link>
          {project && (
            <Link
              className="button"
              to={`/D02?project=${encodeURIComponent(project)}`}
            >
              返回项目配置
            </Link>
          )}
        </div>
      </div>
      {items.length === 0 ? (
        <StatusPanel state="empty">
          <p>当前项目与账户尚无检索记录。</p>
          <Link to="/K10">开始检索验证</Link>
        </StatusPanel>
      ) : (
        <>
          <Panel title="检索记录">
            {items.map((item) => (
              <details
                className="trace-node"
                key={item.retrieval_id}
                open={item.retrieval_id === selected?.retrieval_id}
              >
                <summary>
                  {item.retrieval_id} · {item.question} ·{" "}
                  {statusText[item.status] ?? item.status}
                </summary>
                {traceDetail(item, context)}
              </details>
            ))}
          </Panel>
          {selected && (
            <div className="section-space">
              <Panel
                title="选中检索的片段与依据"
                action={<Pill value={statusText[selected.status] ?? selected.status} />}
              >
                {traceDetail(selected, context)}
              </Panel>
            </div>
          )}
        </>
      )}
    </section>
  );
}

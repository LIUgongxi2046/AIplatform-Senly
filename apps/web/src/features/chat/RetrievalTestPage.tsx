import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { organizationName, resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Facts, Panel, Pill } from "../../components/screen";
import {
  listSources,
  runRetrieval,
  type Retrieval,
  type RetrievalStatus,
} from "./api";

const statusText: Record<RetrievalStatus, string> = {
  Waiting: "等待检索",
  Completed: "检索完成",
  NoEvidence: "没有相关证据",
  AccessDenied: "访问受限",
  Conflict: "来源版本冲突",
  Cancelled: "检索已取消",
  Failed: "检索失败",
};

function ResultBody({ retrieval, organization }: { retrieval: Retrieval; organization: string }) {
  return (
    <div className="section-space">
      <div className="k7-result-head">
        <Pill value={statusText[retrieval.status]} />
        <strong>{retrieval.retrieval_id}</strong>
        <small>{new Date(retrieval.created_at).toLocaleString("zh-CN")}</small>
      </div>
      <Facts
        fields={[
          { name: "检索问题", value: retrieval.question },
          { name: "知识版本", value: retrieval.requested_version ?? "当前发布" },
          {
            name: "查询范围",
            value: `${retrieval.environment_id} · ${organization}`,
          },
          { name: "检索Profile", value: retrieval.profile_version },
          { name: "返回片段", value: retrieval.results.length },
        ]}
      />
      <ol className="k7-process">
        {retrieval.steps.map((step) => (
          <li key={`${step.name}:${step.at}`}>
            <strong>{step.name}</strong>
            <span>{step.detail}</span>
          </li>
        ))}
      </ol>
      {retrieval.answer && <p className="caption">{retrieval.answer}</p>}
      {retrieval.results.map((item) => (
        <article className="k7-retrieval-result" key={item.reference_id}>
          <div>
            <strong>{item.title}</strong>
            <Pill value={`相似度 ${item.score.toFixed(2)}`} />
          </div>
          <p>{item.excerpt}</p>
          <small>
            {item.locator_label} · v{item.doc_version} · {item.chunk_id}
          </small>
          <Link
            className="button"
            to={`/W04?reference=${encodeURIComponent(item.reference_id)}`}
          >
            查阅企业正文
          </Link>
        </article>
      ))}
      {retrieval.results.length === 0 && (
        <p>{retrieval.answer ?? "当前查询没有返回可用证据。"}</p>
      )}
      <Link
        className="text-button"
        to={`/K13?retrieval=${encodeURIComponent(retrieval.retrieval_id)}${
          retrieval.document_id
            ? `&document=${encodeURIComponent(retrieval.document_id)}`
            : ""
        }`}
      >
        查看当前项目检索记录
      </Link>
    </div>
  );
}

export default function RetrievalTestPage({ api, context, params }: ScreenProps) {
  const project = params.get("project");
  const sources = useQuery({
    queryKey: resourceKey(context, "chat-retrieval-sources"),
    queryFn: ({ signal }) => listSources(api, signal),
  });
  const [documentId, setDocumentId] = useState(
    params.get("document") ?? "",
  );
  const [question, setQuestion] = useState(
    "这份资料的核查要求和责任交接是什么？",
  );
  const [topK, setTopK] = useState("5");
  useEffect(() => {
    if (!documentId && sources.data?.items[0])
      setDocumentId(sources.data.items[0].doc_id);
  }, [documentId, sources.data]);
  const selected = sources.data?.items.find(
    (item) => item.doc_id === documentId,
  );
  const requestedVersion = params.get("version") ?? selected?.published_version;
  const retrieval = useMutation({
    mutationFn: () => {
      if (!selected)
        throw new Error("请选择当前已发布的知识资料");
      return runRetrieval(
        api,
        {
          query: question,
          top_k: Number(topK),
          document_id: selected.doc_id,
          doc_version: selected.published_version,
        },
        new AbortController().signal,
      );
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!question.trim() || retrieval.isPending) return;
    retrieval.mutate();
  };
  return (
    <section aria-label="检索测试">
      <div className="page-head">
        <div className="title-group">
          <h1>项目检索验证</h1>
          <p className="page-breadcrumb">
            {project ? `项目 ${project} · ` : ""}
            固定组织、岗位与知识版本的只读检索
          </p>
        </div>
        <div className="actions">
          <Link
            className="button"
            to={
              project
                ? `/K13?project=${encodeURIComponent(project)}${
                    selected ? `&document=${encodeURIComponent(selected.doc_id)}` : ""
                  }`
                : "/K13"
            }
          >
            查看当前项目检索记录
          </Link>
        </div>
      </div>
      {sources.isPending && <StatusPanel state="loading" />}
      {sources.isError && <ErrorPanel error={sources.error} />}
      {retrieval.isError && <ErrorPanel error={retrieval.error} />}
      <div className="configuration">
        <section className="panel panel-pad">
          <div className="panel-head">
            <h2>只读检索</h2>
            <Pill value="项目范围" />
          </div>
          <form id="retrieval-form" onSubmit={submit}>
            <label className="field">
              检索问题
              <textarea
                name="question"
                aria-label="检索问题"
                rows={3}
                maxLength={32000}
                required
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
              />
            </label>
            <label className="field section-space">
              知识资料
              <select
                name="document"
                aria-label="知识资料"
                value={documentId}
                onChange={(event) => setDocumentId(event.target.value)}
                disabled={sources.isPending || retrieval.isPending}
                required
              >
                {sources.data?.items.map((item) => (
                  <option key={item.doc_id} value={item.doc_id}>
                    {item.title} · v{item.published_version}
                  </option>
                ))}
              </select>
            </label>
            <label className="field section-space">
              最多返回片段
              <select
                name="topK"
                aria-label="最多返回片段"
                value={topK}
                onChange={(event) => setTopK(event.target.value)}
                disabled={retrieval.isPending}
              >
                {["3", "5", "10"].map((value) => (
                  <option key={value} value={value}>
                    {value} 条
                  </option>
                ))}
              </select>
            </label>
            <div className="form-actions">
              <button
                className="button primary"
                type="submit"
                disabled={retrieval.isPending || !selected}
              >
                运行检索
              </button>
              {retrieval.data?.results[0] && (
                <Link
                  className="button"
                  to={`/W04?reference=${encodeURIComponent(retrieval.data.results[0].reference_id)}`}
                >
                  查阅企业正文
                </Link>
              )}
            </div>
          </form>
          <div id="retrieval-results">
            <h2>本次结果</h2>
            {retrieval.isPending && <StatusPanel state="waiting" />}
            {retrieval.data ? (
              <ResultBody retrieval={retrieval.data} organization={organizationName(context, retrieval.data.organization_id)} />
            ) : (
              <div className="k7-empty">
                输入问题后运行检索，结果将保留来源版本、片段位置与本次查询范围。
              </div>
            )}
          </div>
        </section>
        <aside>
          <Panel title="项目记录">
            <p className="caption">
              检索记录只关联当前账户、项目知识版本与组织范围。
            </p>
            <Link
              className="text-button"
              to={
                project
                  ? `/K13?project=${encodeURIComponent(project)}${
                      selected ? `&document=${encodeURIComponent(selected.doc_id)}` : ""
                    }`
                  : "/K13"
              }
            >
              查看当前项目检索记录
            </Link>
          </Panel>
          <div className="section-space">
            <Panel title="来源约束">
              <Facts
                fields={[
                  { name: "项目固定", value: requestedVersion ?? "未关联" },
                  {
                    name: "企业当前",
                    value: selected?.published_version ?? "未关联",
                  },
                  {
                    name: "查询岗位",
                    value: context.principal_id,
                  },
                  {
                    name: "组织范围",
                    value: organizationName(context),
                  },
                  {
                    name: "用途",
                    value: "项目知识检索验证",
                  },
                ]}
              />
              <p className="caption">
                缺失版本、越权范围和过期来源会阻止继续检索。
              </p>
            </Panel>
          </div>
        </aside>
      </div>
    </section>
  );
}

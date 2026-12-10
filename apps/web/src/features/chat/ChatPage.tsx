import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { organizationName, resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Icon, Pill } from "../../components/screen";
import { MarkdownView } from "../../components/MarkdownView";
import { PublishedAgentConversation } from "./PublishedAgentConversation";
import {
  createFirstTurn,
  createTurn,
  getRetrieval,
  getThread,
  listThreads,
  submitFeedback,
  type ConversationMessage,
  type FeedbackDecision,
  type ThreadDetail,
} from "./api";

const capabilities = [
  "自动选择能力",
  "经营分析",
  "知识查询",
] as const;

function formatTime(value: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Shanghai",
  }).format(new Date(value));
}

function AssistantAnswer({
  api,
  context,
  message,
  threadId,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  message: ConversationMessage;
  threadId: string;
}) {
  const [feedback, setFeedback] = useState<FeedbackDecision | null>(null);
  const [feedbackError, setFeedbackError] = useState<unknown>(null);
  const retrieval = useQuery({
    queryKey: resourceKey(context, "chat-retrieval", {
      retrieval_id: message.retrieval_id,
    }),
    queryFn: ({ signal }) =>
      getRetrieval(api, message.retrieval_id!, signal),
    enabled: message.retrieval_id !== null,
  });
  const feedbackMutation = useMutation({
    mutationFn: (decision: FeedbackDecision) =>
      submitFeedback(
        api,
        {
          message_id: message.message_id,
          decision,
          reason: null,
        },
        new AbortController().signal,
      ),
    onSuccess: (_, decision) => {

      setFeedback(decision);
      setFeedbackError(null);
    },
    onError: (error: unknown) => setFeedbackError(error),
  });
  const citation = message.citations[0];
  return (
    <article className="message-assistant">
      <div className="assistant-identity">
        <img
          className="message-avatar"
          src="/prototype/assets/master/ip-welcome.png"
          alt="Senly 助手"
        />
        <strong>Senly</strong>
        <Pill
          value={
            message.status === "Completed"
              ? "已核对引用"
              : message.status === "NoEvidence"
                ? "需要补充资料"
                : "已中断"
          }
        />
      </div>
      <div className="message-body markdown-answer"><MarkdownView text={message.text} label="助手答复" /></div>
      {message.citations.map((item, index) => (
        <Link
          className="citation"
          key={item.reference_id}
          to={`/W04?reference=${encodeURIComponent(item.reference_id)}&thread=${encodeURIComponent(threadId)}`}
        >
          {index + 1} · {item.title}，{item.locator_label}
        </Link>
      ))}
      {message.retrieval_id !== null && (
        <details className="agent-process">
          <summary>
            <Icon name="workflow" alt="" />
            <span>Agent 处理过程</span>
            <small>
              {retrieval.data
                ? `${retrieval.data.steps.length} 个步骤 · ${
                    retrieval.data.status === "Completed"
                      ? "检索完成"
                      : retrieval.data.status
                  }`
                : "正在读取执行过程"}
            </small>
          </summary>
          {retrieval.isError && <ErrorPanel error={retrieval.error} />}
          {retrieval.data && (
            <>
              <ol>
                {retrieval.data.steps.map((step, index) => (
                  <li key={`${step.name}:${step.at}`}>
                    <span>{index + 1}</span>
                    <div>
                      <p>
                        <strong>{step.name}</strong>
                      </p>
                      <p>{step.detail}</p>
                      <small>{formatTime(step.at)}</small>
                    </div>
                  </li>
                ))}
              </ol>
              <div className="conversation6-process-footer">
                <span>检索记录 {retrieval.data.retrieval_id}</span>
                <Link
                  className="text-button"
                  to={`/K13?retrieval=${encodeURIComponent(retrieval.data.retrieval_id)}`}
                >
                  查看检索轨迹
                </Link>
              </div>
            </>
          )}
        </details>
      )}
      <div className="message-actions">
        <button
          className="button"
          type="button"
          disabled={feedbackMutation.isPending}
          aria-pressed={feedback === "Adopted"}
          onClick={() => feedbackMutation.mutate("Adopted")}
        >
          有帮助
        </button>
        <button
          className="text-button"
          type="button"
          disabled={feedbackMutation.isPending}
          aria-pressed={feedback === "NotAdopted"}
          onClick={() => feedbackMutation.mutate("NotAdopted")}
        >
          没帮助
        </button>
        {feedback !== null && (
          <span className="caption" role="status">
            反馈已记录
          </span>
        )}
        {message.retrieval_id !== null && (
          <Link
            className="text-button"
            to={`/W05?thread=${encodeURIComponent(threadId)}&retrieval=${encodeURIComponent(message.retrieval_id)}`}
          >
            转交处理
          </Link>
        )}
      </div>
      {feedbackError !== null && <ErrorPanel error={feedbackError} />}
      {citation && (
        <p className="caption">
          引用来源 {citation.source_ref} · 固定版本 v{citation.doc_version}
        </p>
      )}
      {retrieval.data?.usage && (
        <p className="caption" data-testid="chat-model-usage">
          模型 {retrieval.data.usage.model_version} · Token 消耗：输入{" "}
          {retrieval.data.usage.input_tokens ?? "未知"} / 输出{" "}
          {retrieval.data.usage.output_tokens ?? "未知"} / 合计{" "}
          {retrieval.data.usage.total_tokens ?? "未知"} ·{" "}
          <Link
            className="text-button"
            to={`/R02?run=${encodeURIComponent(retrieval.data.usage.run_id)}`}
          >
            查看运行记录
          </Link>
        </p>
      )}
    </article>
  );
}

function MessageView({
  api,
  context,
  message,
  threadId,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  message: ConversationMessage;
  threadId: string;
}) {
  if (message.role === "User")
    return <div className="message-user">{message.text}</div>;
  return (
    <AssistantAnswer
      api={api}
      context={context}
      message={message}
      threadId={threadId}
    />
  );
}

function EmptyConversation({ onPrompt }: { onPrompt: (value: string) => void }) {
  return (
    <div className="conversation-welcome">
      <img
        className="chat-character"
        src="/prototype/assets/master/ip-welcome.png"
        alt="Senly 助手"
      />
      <h2>和 Senly 开始一项工作</h2>
      <p className="muted">查询知识、分析经营，或处理一项工作</p>
      <div className="suggestions">
        {["生成今日经营日报", "查询门店库存异常", "查询会员服务政策"].map(
          (prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => onPrompt(prompt)}
            >
              {prompt}
              <Icon name="arrow-up" alt="" />
            </button>
          ),
        )}
      </div>
    </div>
  );
}

interface PendingTurn {
  scope: string;
  controller: AbortController;
  receipt: Promise<{ thread: string } | { error: unknown }>;
}

const pendingTurns = new WeakMap<ScreenProps["api"], PendingTurn>();

function ConversationWorkspace({
  api,
  context,
  params,
  answerPage,
}: ScreenProps & { answerPage: boolean }) {
  const navigate = useNavigate();
  const location = useLocation();
  const scope = JSON.stringify([location.key, context.principal_id, context.environment_id,
    context.organization_id, context.scope_id, context.membership_id, context.position_id,
    context.purpose, context.session_id, location.pathname, location.search]);
  const mounted = useRef(false);
  const [recovering, setRecovering] = useState(false);
  const [recoveryError, setRecoveryError] = useState<unknown>(null);
  const selectedAgent = answerPage ? null : params.get("agent");
  const queryClient = useQueryClient();
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [draft, setDraft] = useState("");
  const [capability, setCapability] = useState<string>(capabilities[0]);
  const [fileName, setFileName] = useState("");
  const [cancelled, setCancelled] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const firstCommand = useRef<{ signature: string; key: string } | null>(null);
  const [selected, setSelected] = useState<string | null>(
    params.get("thread"),
  );
  useEffect(() => {
    setSelected(params.get("thread"));
  }, [params]);
  useEffect(() => {
    mounted.current = true;
    let active = true;
    const pending = pendingTurns.get(api);
    if (pending && pending.scope === scope) {
      setRecovering(true);
      abort.current = pending.controller;
      void pending.receipt.then(outcome => {
        if (!active || pendingTurns.get(api) !== pending) return;
        pendingTurns.delete(api);
        setRecovering(false);
        abort.current = null;
        if (pending.controller.signal.aborted) return;
        if ("error" in outcome) {
          setRecoveryError(outcome.error);
          return;
        }
        void queryClient.invalidateQueries({queryKey: resourceKey(context, "chat-thread", {thread: outcome.thread})});
        navigate(`/W03?thread=${encodeURIComponent(outcome.thread)}`, {replace: true});
      });
    } else if (pending) {
      pending.controller.abort();
      pendingTurns.delete(api);
    }
    return () => { active = false; mounted.current = false; };
  }, [api, scope, navigate, queryClient, context]);
  const history = useQuery({
    queryKey: resourceKey(context, "chat-threads", { search }),
    queryFn: ({ signal }) =>
      listThreads(api, signal, { query: search, limit: 8 }),
  });
  const selectedId =
    selected ?? (answerPage ? (history.data?.items[0]?.thread_id ?? null) : null);
  const detail = useQuery({
    queryKey: resourceKey(context, "chat-thread", { thread: selectedId }),
    queryFn: ({ signal }) => getThread(api, selectedId!, signal),
    enabled: selectedId !== null,
  });
  const thread: ThreadDetail["thread"] | undefined = detail.data?.thread;
  const messages = detail.data?.messages ?? [];
  const readOnly = thread?.status === "Archived" || params.get("readonly") === "1";
  const send = useMutation({
    mutationFn: async (text: string) => {
      abort.current ??= new AbortController();
      const signal = abort.current.signal;
      let request: ReturnType<typeof createTurn>;
      if (selectedId === null) {
        const signature = JSON.stringify([text, capability]);
        if (firstCommand.current?.signature !== signature)
          firstCommand.current = {signature, key: crypto.randomUUID()};
        request = createFirstTurn(api, {question: text, capability, top_k: 5, document_id: null,
          doc_version: null, expected_thread_version: "1"}, firstCommand.current.key, signal);
      } else request = createTurn(
        api,
        selectedId,
        {
          question: text,
          capability,
          top_k: 5,
          document_id: null,
          doc_version: null,
          expected_thread_version: thread?.version ?? null,
        },
        signal,
      );
      pendingTurns.set(api, {scope, controller: abort.current,
        receipt: request.then(result => ({thread: result.thread.thread_id}), (error: unknown) => ({error}))});
      return request;
    },
    onMutate: () => {
      if (abort.current === null) abort.current = new AbortController();
      setCancelled(false);
    },
    onSuccess: (result) => {
      if (!mounted.current || abort.current?.signal.aborted) return;
      pendingTurns.delete(api);
      firstCommand.current = null;
      setDraft("");
      setFileName("");
      setSelected(result.thread.thread_id);
      void queryClient.invalidateQueries({
        queryKey: resourceKey(context, "chat-threads"),
      });
      const threadKey = resourceKey(context, "chat-thread", {thread: result.thread.thread_id});
      const previous = queryClient.getQueryData<ThreadDetail>(threadKey);
      if (selectedId === null || (previous && previous.thread.version === thread?.version))
        queryClient.setQueryData(threadKey, {thread: result.thread, messages: [
          ...(selectedId === null ? [] : previous?.messages ?? []), result.user_message, result.assistant_message,
        ]});
      else void queryClient.invalidateQueries({queryKey: threadKey});
      if (!answerPage)
        navigate(`/W03?thread=${encodeURIComponent(result.thread.thread_id)}`);
    },
    onSettled: () => {
      if (mounted.current && pendingTurns.get(api)?.controller === abort.current) pendingTurns.delete(api);
      abort.current = null;
    },
  });
  const pending = send.isPending || recovering;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (readOnly || pending || !draft.trim()) return;
    setRecoveryError(null);
    if (fileName) {
      send.reset();
      return;
    }
    send.mutate(draft.trim());
  };
  const stop = () => {
    abort.current?.abort();
    setCancelled(true);
  };
  const newChat = () => {
    firstCommand.current = null;
    setSelected(null);
    setDraft("");
    setFileName("");
    send.reset();
    navigate("/W02");
  };
  return (
    <section aria-label={answerPage ? "知识回答" : "对话"}>
      {pending && (
        <StatusPanel state="waiting">
          <p>正在检索当前有效资料并生成有依据回答</p>
          <button className="button" type="button" onClick={stop}>
            停止回答
          </button>
        </StatusPanel>
      )}
      {cancelled && <StatusPanel state="cancelled" />}
      {history.isPending && <StatusPanel state="loading" />}
      {history.isError && <ErrorPanel error={history.error} onRead={() => void history.refetch()} />}
      {detail.isLoading && selectedId !== null && <StatusPanel state="loading" />}
      {detail.isError && <ErrorPanel error={detail.error} onRead={() => void detail.refetch()} />}
      {send.isError && !cancelled && <ErrorPanel error={send.error} />}
      {recoveryError != null && !cancelled && <ErrorPanel error={recoveryError} operation="write" />}
      <div className="conversation-shell">
        <aside className="conversation-history" aria-label="会话历史">
          <div className="conversation6-history-head">
            <strong>会话记录</strong>
            <button className="text-button" type="button" disabled={pending} onClick={newChat}>
              新建对话
            </button>
          </div>
          <form
            className="conversation6-history-search"
            onSubmit={(event) => {
              event.preventDefault();
              setSearch(searchInput.trim());
            }}
          >
            <label className="search-field">
              <Icon name="search" alt="" />
              <input
                type="search"
                aria-label="搜索会话记录"
                placeholder="搜索会话记录"
                value={searchInput}
                onChange={(event) => setSearchInput(event.target.value)}
              />
            </label>
          </form>
          <p>今天</p>
          {history.data?.items.map((item) => (
            <button
              className={`history-item ${item.thread_id === selectedId ? "selected" : ""}`}
              key={item.thread_id}
              type="button"
              onClick={() => {
                setSelected(item.thread_id);
                navigate(`/W03?thread=${encodeURIComponent(item.thread_id)}`);
              }}
            >
              {item.title}
              <small>{formatTime(item.updated_at)}</small>
            </button>
          ))}
          {history.data?.items.length === 0 && (
            <p className="caption">当前没有会话记录</p>
          )}
          <div className="conversation6-history-footer">
            <Link to="/W12">成果文件</Link>
            {history.data?.next_cursor && <span>还有更早的会话</span>}
          </div>
        </aside>
        <section className="conversation-main">
          <div className="conversation-context">
            <span>
              <Icon name="lock-keyhole" alt="" />
              {organizationName(context)}
            </span>
            <Pill value={readOnly ? "只读会话" : "岗位能力已启用"} />
          </div>
          {selectedAgent !== null ? <PublishedAgentConversation key={selectedAgent} api={api} context={context} agent={selectedAgent} /> : <>
          <div className="messages" aria-live="polite">
            {messages.length === 0 &&
            (selectedId === null || !detail.isLoading) && !pending ? (
              answerPage ? (
                <StatusPanel state="empty">
                  <p>当前没有可读取的回答</p>
                  <Link to="/W02">开始新对话</Link>
                </StatusPanel>
              ) : (
                <EmptyConversation onPrompt={setDraft} />
              )
            ) : (
              messages.map((message) => (
                <MessageView
                  key={message.message_id}
                  api={api}
                  context={context}
                  message={message}
                  threadId={message.thread_id}
                />
              ))
            )}
            {send.isPending && <div className="message-user">{send.variables}</div>}
          </div>
          {!readOnly && (
            <form className="composer" id="chat-form" onSubmit={submit}>
              <textarea
                id="chat-message"
                name="message"
                aria-label="问题"
                placeholder="输入问题，或描述需要处理的工作…"
                required
                maxLength={32000}
                value={draft}
                disabled={pending}
                onChange={(event) => setDraft(event.target.value)}
              />
              <div className="composer-footer">
                <div className="actions">
                  <label className="icon-button" aria-label="添加业务资料">
                    <Icon name="paperclip" alt="" />
                    <input
                      type="file"
                      id="chat-file"
                      hidden
                      accept=".pdf,.docx,.xlsx,.txt,.md"
                      disabled
                      onChange={(event) =>
                        setFileName(event.target.files?.[0]?.name ?? "")
                      }
                    />
                  </label>
                  <select
                    className="select"
                    name="capability"
                    aria-label="岗位能力"
                    value={capability}
                    disabled={pending}
                    onChange={(event) => setCapability(event.target.value)}
                  >
                    {capabilities.map((item) => (
                      <option key={item}>{item}</option>
                    ))}
                  </select>
                  <span id="chat-file-name" className="caption">
                    {fileName || ""}
                  </span>
                </div>
                <button
                  className="button primary send-button"
                  type="submit"
                  aria-label="发送问题"
                  disabled={pending || !draft.trim()}
                >
                  <Icon name="arrow-up" alt="" />
                </button>
              </div>
            </form>
          )}
          </>}
        </section>
      </div>
    </section>
  );
}

export default function ChatPage(props: ScreenProps) {
  const answerPage = props.context.screen_id === "W03";
  return (
    <ConversationWorkspace
      key={`${props.context.screen_id}:${props.context.request_epoch}:${props.params.get("thread") ?? ""}:${props.params.get("agent") ?? ""}`}
      {...props}
      answerPage={answerPage}
    />
  );
}

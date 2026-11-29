import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { CreateRunRequest, RunView } from "@senly/contracts";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Icon } from "../../components/screen";
import { MarkdownView } from "../../components/MarkdownView";
import { readApplicationSchema, readPublishedApplication } from "../catalog/api";
import { createRun, getRun, listSteps, readResult, submittedSteps, type SubmissionStep } from "../runtime/api";
import { stateLabel } from "../runtime/common";

const workflowDuration = 60 * 60 * 1000;
const acceptedRuns = new Map<string, { scope: string; run: RunView; question: string }>();
const inFlightRuns = new Map<string, { key: string; manifest: string; question: string }>();
const receiptListeners = new Set<() => void>();

function notifyReceiptListeners() {
  for (const listener of receiptListeners) listener();
}

function readVariables(value: string): Record<string, unknown> {
  const json: unknown = JSON.parse(value);
  if (json === null || typeof json !== "object" || Array.isArray(json))
    throw new Error("任务变量需要填写 JSON 对象");
  return json as Record<string, unknown>;
}

function objectValue(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function executing(run: RunView) {
  return run.execution_state === "Created" || run.execution_state === "Running";
}

function ExecutionSteps({ steps }: { steps: SubmissionStep[] }) {
  const names: Record<string, string> = {start: "接收问题", analysis: "模型分析", end: "返回结果"};
  return <section className="agent-process" aria-label="智能体执行过程"><strong>执行节点</strong>
    <ol>{steps.map(step => <li key={step.step_id}><div><strong>{names[step.node_key] ?? step.node_key}</strong>
      <p>{stateLabel(step.status)}</p></div></li>)}</ol></section>;
}

function AgentAnswer({ api, context, run, resultRef }: Pick<ScreenProps, "api" | "context"> & { run: RunView; resultRef: string | null }) {
  const result = useQuery({
    queryKey: resourceKey(context, "agent-answer", [run.run_id, resultRef]),
    queryFn: async ({ signal }) => {
      if (!resultRef) throw new Error("当前任务缺少最终结果引用");
      const { content } = await readResult(api, resultRef, signal);
      if (!objectValue(content)) throw new Error("当前任务的结果格式无效");
      const output = objectValue(content.workflow) ? content.workflow.output : content.variables;
      if (!objectValue(output) || typeof output.answer !== "string" || !output.answer.trim())
        throw new Error("当前任务缺少答复正文");
      return output.answer;
    },
  });
  if (result.isPending) return <StatusPanel state="loading" />;
  if (result.isError) return <ErrorPanel error={result.error} onRead={result.refetch} />;
  return <article className="message-assistant"><div className="message-body markdown-answer"><MarkdownView text={result.data} label="智能体答复" /></div></article>;
}

export function PublishedAgentConversation({
  api,
  context,
  agent,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  agent: string;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState("");
  const [variables, setVariables] = useState("{}");
  const [showSchema, setShowSchema] = useState(false);
  const [, setReceiptRevision] = useState(0);
  const scopeTag = JSON.stringify([
    context.principal_id, context.environment_id, context.organization_id, context.session_id,
    context.scope_id, context.membership_id, context.position_id, context.purpose,
  ]);
  const receiptKey = `${scopeTag}:${agent}`;
  const command = useRef<{
    signature: string;
    key: string;
    body: CreateRunRequest;
  } | null>(null);
  useEffect(() => {
    for (const [key, entry] of acceptedRuns) {
      if (entry.scope !== scopeTag) acceptedRuns.delete(key);
    }
    const listener = () => setReceiptRevision((value) => value + 1);
    receiptListeners.add(listener);
    return () => {
      receiptListeners.delete(listener);
    };
  }, [scopeTag]);
  const release = useQuery({
    queryKey: resourceKey(context, "published-agent-input", agent),
    queryFn: async ({ signal }) => {
      const entry = await readPublishedApplication(api, agent, signal);
      const published = entry.release_pointer;
      if (
        entry.application_id !== agent ||
        entry.environment_id !== context.environment_id ||
        entry.organization_id !== context.organization_id ||
        entry.status !== "Published" ||
        published?.status !== "ACTIVE" ||
        published.application_id !== entry.application_id ||
        published.environment_id !== context.environment_id ||
        published.organization_id !== context.organization_id ||
        (context.purpose && entry.definition.purpose !== context.purpose)
      ) throw new Error("发布版本与当前工作范围不一致");
      const schema = await readApplicationSchema(
        api, context, entry.definition.input_schema_ref, signal,
      );
      return { entry, published, schema };
    },
  });
  const launch = useMutation({
    mutationFn: async ({ text, raw }: { text: string; raw: string }) => {
      if (!release.data) throw new Error("当前应用没有可使用的发布版本");
      const { entry, published } = release.data;
      const schema = release.data.schema;
      const input = {
        text,
        variables: objectValue(schema) && schema["x-senly-message-variable"] === "question"
          ? { question: text } : readVariables(raw),
        resource_ids: [],
      };
      const signature = JSON.stringify([published.manifest_id, input]);
      if (command.current?.signature !== signature)
        command.current = {
          signature,
          key: crypto.randomUUID(),
          body: {
            application_id: entry.application_id,
            manifest_id: published.manifest_id,
            purpose: entry.definition.purpose,
            deadline_at: new Date(Date.now() + workflowDuration).toISOString(),
            input,
          },
        };
      const current = command.current;
      inFlightRuns.set(receiptKey, {key: current.key, manifest: published.manifest_id, question: text});
      notifyReceiptListeners();
      try {
        const run = await createRun(
          api,
          current.body,
          current.key,
          new AbortController().signal,
        );
        if (
          run.manifest_id !== published.manifest_id ||
          run.initiator_id !== context.principal_id ||
          run.environment_id !== context.environment_id ||
          run.organization_id !== context.organization_id
        ) throw new Error("任务回执与当前发布版本不一致");
        acceptedRuns.set(receiptKey, { scope: scopeTag, run, question: text });
        void queryClient.invalidateQueries({queryKey: ["session"], exact: true});
        return run;
      } finally {
        inFlightRuns.delete(receiptKey);
        notifyReceiptListeners();
      }
    },
    onSuccess: () => { command.current = null; setDraft(""); },
  });
  const submission = inFlightRuns.get(receiptKey);
  const pending = launch.isPending || !!submission;
  const liveSteps = useQuery({
    queryKey: resourceKey(context, "agent-submission-steps", [agent, submission?.manifest, submission?.key]),
    enabled: !!submission,
    queryFn: ({signal}) => submittedSteps(api, agent, submission!.manifest, submission!.key, signal),
    refetchInterval: query => query.state.error ? false : 800,
  });
  const saved = acceptedRuns.get(receiptKey);
  const receipt = launch.isError ? undefined : saved?.run;
  const progress = useQuery({
    queryKey: resourceKey(context, "agent-run-progress", receipt?.run_id ?? ""),
    enabled: !!receipt && executing(receipt),
    queryFn: async ({ signal }) => {
      if (!receipt) throw new Error("任务回执缺少运行编号");
      const current = await getRun(api, receipt.run_id, signal);
      if (current.run_id !== receipt.run_id || current.manifest_id !== receipt.manifest_id ||
          current.initiator_id !== context.principal_id || current.environment_id !== context.environment_id ||
          current.organization_id !== context.organization_id) throw new Error("任务进度与当前工作范围不一致");
      return current;
    },
    refetchInterval: ({ state }) => state.data && executing(state.data) ? 2000 : false,
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (release.isSuccess && !pending && draft.trim()) launch.mutate({ text: draft.trim(), raw: variables });
  };
  const currentRun = progress.data ?? receipt;
  const accepted = currentRun?.manifest_id === release.data?.published.manifest_id ? currentRun : undefined;
  const readableRun = release.data ? accepted : currentRun;
  const confirmedSteps = useQuery({
    queryKey: resourceKey(context, "agent-run-steps", [readableRun?.run_id, readableRun?.version]),
    enabled: !!readableRun && !pending,
    queryFn: ({signal}) => listSteps(api, readableRun!.run_id, signal),
    refetchInterval: readableRun && executing(readableRun) ? 1500 : false,
  });
  if (release.isError) return <ErrorPanel error={release.error} onRead={release.refetch} />;
  const entry = release.data?.entry;
  const schema = release.data?.schema;
  const usesQuestion = objectValue(schema) && schema["x-senly-message-variable"] === "question";
  const example = usesQuestion && Array.isArray(schema.examples) ? schema.examples[0] : null;
  const features = entry?.definition.chatflow_features;
  const details = `/A02?${new URLSearchParams({ agent })}`;
  const completeSteps = confirmedSteps.data?.items;
  const steps = pending ? liveSteps.data : completeSteps && [...completeSteps].sort((a,b) =>
    (a.started_at ?? a.occurred_at ?? "~").localeCompare(b.started_at ?? b.occurred_at ?? "~"));
  const question = pending || launch.isError ? submission?.question ?? launch.variables?.text : accepted && saved?.question;
  return <>
    {entry && <div className="product-chat-agent">
      <span className="icon-tile"><Icon name="workflow" /></span>
      <div>
        <strong>{entry.name}</strong>
        <small>修订 {entry.revision} · Senly 工作台</small>
      </div>
      <button
        className="button"
        type="button"
        aria-expanded={showSchema}
        onClick={() => setShowSchema(!showSchema)}
      >
        查看资料
      </button>
      <Link className="button" to={details}>智能体详情</Link>
    </div>}
    {entry && showSchema && (
      <pre className="product-code" aria-label="当前发布的输入 Schema">
        {JSON.stringify(schema, null, 2)}
      </pre>
    )}
    <div className="messages" aria-live="polite">
      {release.isPending && <StatusPanel state="loading" title="正在读取智能体配置">
        <p>可以输入问题，配置就绪后即可发送。</p>
      </StatusPanel>}
      {question && <div className="message-user">{question}</div>}
      {!!steps?.length && <ExecutionSteps steps={steps} />}
      {pending && liveSteps.isError && <ErrorPanel error={liveSteps.error} onRead={liveSteps.refetch} />}
      {!pending && confirmedSteps.isError && <ErrorPanel error={confirmedSteps.error} onRead={confirmedSteps.refetch} />}
      {progress.isError && <ErrorPanel error={progress.error} onRead={progress.refetch} />}
      {accepted && !pending ? (
        <div className="panel" role="status" aria-label="任务受理回执">
          <h2>{usesQuestion && accepted.execution_state === "Succeeded" ? "处理结果" : "任务已受理"}</h2>
          {usesQuestion && accepted.execution_state === "Succeeded" && (completeSteps
            ? <AgentAnswer api={api} context={context} run={accepted} resultRef={completeSteps.find(step => step.run_id === accepted.run_id && step.node_key === "end")?.result_ref ?? null} />
            : !confirmedSteps.isError && <StatusPanel state="loading" />)}
          <p>{stateLabel(accepted.execution_state)} · {accepted.run_id}</p>
          <div className="form-actions">
            <Link className="button primary" to={`/R09?${new URLSearchParams({ run: accepted.run_id })}`}>
              查看运行追踪（R09）
            </Link>
            <Link className="button" to={`/R02?${new URLSearchParams({ run: accepted.run_id })}`}>
              查看任务详情
            </Link>
          </div>
        </div>
      ) : entry && !pending && <div className="conversation-welcome">
        <img src="/prototype/assets/master/ip-welcome.png" alt="Senly 助手" />
        <h2>使用{entry.name}</h2>
        {objectValue(example) && typeof example.question === "string" && (
          <div className="suggestions"><button type="button" onClick={() => setDraft(String(example.question))}>
            {example.question}<Icon name="arrow-up" />
          </button></div>
        )}
        {features?.opening_message && <p>{features.opening_message}</p>}
        {!!features?.suggested_questions.length && (
          <div className="suggestions">
            {features.suggested_questions.map((question) => (
              <button key={question} type="button" onClick={() => setDraft(question)}>
                {question}<Icon name="arrow-up" />
              </button>
            ))}
          </div>
        )}
      </div>}
      {pending && !steps?.length && <StatusPanel state="waiting">正在提交任务</StatusPanel>}
      {launch.isError && <ErrorPanel error={launch.error} operation="write" />}
    </div>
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
      {entry && !usesQuestion && <label className="field">
        <span>任务变量（JSON）</span>
        <textarea
          aria-label="任务变量（JSON）"
          value={variables}
          disabled={pending}
          onChange={(event) => setVariables(event.target.value)}
        />
      </label>}
      <div className="composer-footer">
        <div className="actions">
          {entry && <select
            className="select"
            name="capability"
            aria-label="岗位能力"
            value={entry.application_id}
            onChange={() => navigate("/W02")}
          >
            <option value={entry.application_id}>{entry.name}</option>
            <option value="">自动选择能力</option>
          </select>}
        </div>
        <button
          className="button primary send-button"
          type="submit"
          aria-label="发送问题"
          disabled={!entry || !draft.trim() || pending}
        >
          <Icon name="arrow-up" />
        </button>
      </div>
    </form>
  </>;
}

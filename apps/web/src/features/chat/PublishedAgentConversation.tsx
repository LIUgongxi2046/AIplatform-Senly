import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { CreateRunRequest, RunView } from "@senly/contracts";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Icon } from "../../components/screen";
import { readApplicationSchema, readPublishedApplication } from "../catalog/api";
import { createRun } from "../runtime/api";
import { stateLabel } from "../runtime/common";

const workflowDuration = 60 * 60 * 1000;
const acceptedRuns = new Map<string, { scope: string; run: RunView }>();
const inFlightRuns = new Set<string>();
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
  const [draft, setDraft] = useState("");
  const [variables, setVariables] = useState("{}");
  const [showSchema, setShowSchema] = useState(false);
  const [, setReceiptRevision] = useState(0);
  const scopeTag = `${context.principal_id}:${context.environment_id}:${context.organization_id}`;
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
      const input = { text, variables: readVariables(raw), resource_ids: [] };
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
      inFlightRuns.add(receiptKey);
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
        acceptedRuns.set(receiptKey, { scope: scopeTag, run });
        return run;
      } finally {
        inFlightRuns.delete(receiptKey);
        notifyReceiptListeners();
      }
    },
  });
  const pending = launch.isPending || inFlightRuns.has(receiptKey);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!pending && draft.trim()) launch.mutate({ text: draft.trim(), raw: variables });
  };
  if (release.isPending) return <StatusPanel state="loading" />;
  if (release.isError) return <ErrorPanel error={release.error} />;
  const { entry, schema } = release.data;
  const features = entry.definition.chatflow_features;
  const details = `/A02?${new URLSearchParams({ agent })}`;
  const accepted = launch.data ?? acceptedRuns.get(receiptKey)?.run;
  return <>
    <div className="product-chat-agent">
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
    </div>
    {showSchema && (
      <pre className="product-code" aria-label="当前发布的输入 Schema">
        {JSON.stringify(schema, null, 2)}
      </pre>
    )}
    <div className="messages" aria-live="polite">
      {accepted ? (
        <div className="panel" role="status" aria-label="任务受理回执">
          <h2>任务已受理</h2>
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
      ) : <div className="conversation-welcome">
        <img src="/prototype/assets/master/ip-welcome.png" alt="Senly 助手" />
        <h2>使用{entry.name}</h2>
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
      {pending && <StatusPanel state="waiting">正在提交任务</StatusPanel>}
      {launch.isError && <ErrorPanel error={launch.error} />}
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
      <label className="field">
        <span>任务变量（JSON）</span>
        <textarea
          aria-label="任务变量（JSON）"
          value={variables}
          disabled={pending}
          onChange={(event) => setVariables(event.target.value)}
        />
      </label>
      <div className="composer-footer">
        <div className="actions">
          <select
            className="select"
            name="capability"
            aria-label="岗位能力"
            value={entry.application_id}
            onChange={() => navigate("/W02")}
          >
            <option value={entry.application_id}>{entry.name}</option>
            <option value="">自动选择能力</option>
          </select>
        </div>
        <button
          className="button primary send-button"
          type="submit"
          aria-label="发送问题"
          disabled={!draft.trim() || pending}
        >
          <Icon name="arrow-up" />
        </button>
      </div>
    </form>
  </>;
}

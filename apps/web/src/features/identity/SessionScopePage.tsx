import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import type {
  SessionView,
  SessionScopeSelectionInput,
} from "@senly/contracts/core";
import { ApiClient, ApiError } from "../../lib/api";
import { ErrorPanel } from "../../components/States";

export function SessionScopePage({
  api,
  session,
  selected,
  refresh,
}: {
  api: ApiClient;
  session: SessionView;
  selected: (session: SessionView) => void;
  refresh: () => Promise<unknown>;
}) {
  const current = session.current_scope;
  const [organization, setOrganization] = useState(
    current?.organization_id ?? "",
  );
  const [environment, setEnvironment] = useState(current?.environment_id ?? "");
  const [membership, setMembership] = useState(current?.membership_id ?? "");
  const [purpose, setPurpose] = useState(current?.purpose ?? "");
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const busy = useRef(false);
  const action = useRef<{ fingerprint: string; key: string } | null>(null);
  const abort = useRef(new AbortController());
  useEffect(() => {
    const controller = new AbortController();
    abort.current = controller;
    return () => controller.abort();
  }, []);
  const organizations = [
    ...new Set(session.memberships.map((item) => item.organization_id)),
  ];
  const capabilities = session.capabilities.filter(
    (item) => item.organization_id === organization,
  );
  const environments = [
    ...new Set(capabilities.map((item) => item.environment_id)),
  ];
  const memberships = session.memberships.filter(
    (item) =>
      item.organization_id === organization &&
      item.membership_id &&
      item.position_id,
  );
  const member = memberships.find((item) => item.membership_id === membership);
  const purposes = [
    ...new Set(
      capabilities
        .filter((item) => item.environment_id === environment)
        .map((item) => item.purpose),
    ),
  ];
  const blocked =
    pending || (error instanceof ApiError && error.status === 409);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (
      busy.current ||
      blocked ||
      !member?.membership_id ||
      !member.position_id
    )
      return;
    const input: SessionScopeSelectionInput = {
      organization_id: organization,
      environment_id: environment,
      membership_id: member.membership_id,
      position_id: member.position_id,
      purpose,
      policy_version: session.policy_version,
      expected_scope_version: current?.scope_version ?? null,
    };
    const fingerprint = JSON.stringify(input);
    if (action.current?.fingerprint !== fingerprint)
      action.current = { fingerprint, key: crypto.randomUUID() };
    busy.current = true;
    setPending(true);
    setError(null);
    const signal = abort.current.signal;
    const execute = async () => {
      const saved = await api.selectScope(input, action.current!.key, signal);
      const reread = await api.session(signal);
      signal.throwIfAborted();
      if (
        reread.principal.principal_id !== session.principal.principal_id ||
        reread.current_scope?.scope_id !== saved.current_scope?.scope_id ||
        reread.current_scope?.scope_version !==
          saved.current_scope?.scope_version ||
        !reread.current_scope
      )
        throw new Error("当前会话范围已经变化，请重新读取当前身份");
      action.current = null;
      selected(reread);
    };
    void execute()
      .then(undefined, (failure: unknown) => {
        if (!signal.aborted) setError(failure);
      })
      .finally(() => {
        if (!signal.aborted) {
          busy.current = false;
          setPending(false);
        }
      });
  };
  return (
    <form aria-label="组织与岗位选择" aria-busy={pending} onSubmit={submit}>
      <label>
        当前身份
        <input readOnly value={session.principal.display_name} />
      </label>
      <label>
        身份编号
        <input readOnly value={session.principal.principal_id} />
      </label>
      <label>
        授权组织
        <select
          required
          disabled={pending}
          value={organization}
          onChange={(event) => {
            setOrganization(event.target.value);
            setEnvironment("");
            setMembership("");
            setPurpose("");
          }}
        >
          <option value="">请选择组织</option>
          {organizations.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </select>
      </label>
      <label>
        当前环境
        <select
          required
          disabled={pending}
          value={environment}
          onChange={(event) => {
            setEnvironment(event.target.value);
            setPurpose("");
          }}
        >
          <option value="">请选择环境</option>
          {environments.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </select>
      </label>
      <label>
        当前任职
        <select
          required
          disabled={pending}
          value={membership}
          onChange={(event) => setMembership(event.target.value)}
        >
          <option value="">请选择任职与岗位</option>
          {memberships.map((item) => (
            <option key={item.membership_id} value={item.membership_id!}>
              {item.membership_id} / {item.position_id}
            </option>
          ))}
        </select>
      </label>
      <label>
        当前岗位
        <input readOnly value={member?.position_id ?? ""} />
      </label>
      <label>
        访问用途
        <select
          required
          disabled={pending}
          value={purpose}
          onChange={(event) => setPurpose(event.target.value)}
        >
          <option value="">请选择用途</option>
          {purposes.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </label>
      <p>任职与岗位信息来自当前身份服务，资源操作继续复验相应授权。</p>
      {organizations.length === 0 && <p>当前没有有效任职</p>}
      {organization && memberships.length === 0 && (
        <p>当前组织尚未提供可选择的任职与岗位，请联系身份负责人。</p>
      )}
      {current && (
        <p>
          当前范围版本 {current.scope_version}，有效期限 {current.expires_at}
        </p>
      )}
      {error !== null && <ErrorPanel error={error} />}
      {error !== null && (
        <button
          type="button"
          disabled={pending}
          onClick={() => {
            setPending(true);
            void refresh()
              .then(() => {
                action.current = null;
                setError(null);
              }, setError)
              .finally(() => {
                if (!abort.current.signal.aborted) setPending(false);
              });
          }}
        >
          重新读取当前身份
        </button>
      )}
      <button
        type="submit"
        disabled={
          blocked || !member || !organization || !environment || !purpose
        }
      >
        进入工作空间
      </button>
    </form>
  );
}

import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Facts, Metrics, PageHead, Panel, Pill } from "../../components/screen";
import {
  callTool,
  getTool,
  listApis,
  listTools,
  registerTool,
  verifyTool,
} from "./api";
import type {
  CallView,
  ToolRegistrationInput,
  VerificationReport,
} from "./api";

const DEFAULT_INPUT_SCHEMA = JSON.stringify(
  {
    type: "object",
    properties: {
      query: { type: "string" },
      tag: { type: "string" },
    },
    required: ["query"],
  },
  null,
  2,
);

const DEFAULT_CALL_ARGS = JSON.stringify(
  { query: "hello-m2-web", tag: "ui-test" },
  null,
  2,
);

export default function ToolDirectoryPage({
  api,
  context,
  params,
  navigation,
}: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const requestedApiId = params.get("api") ?? "";
  const requestedToolId = params.get("tool") ?? "";
  const [search, setSearch] = useState("");
  const [selectedApiId, setSelectedApiId] = useState(requestedApiId);
  const [verificationReport, setVerificationReport] =
    useState<VerificationReport | null>(null);
  const [lastCall, setLastCall] = useState<CallView | null>(null);
  const [schemaError, setSchemaError] = useState<string | null>(null);
  const [argsError, setArgsError] = useState<string | null>(null);
  const registerKey = useRef<{ signature: string; key: string } | null>(null);

  const tools = useQuery({
    queryKey: resourceKey(context, "tooling-tools", search.trim()),
    queryFn: ({ signal }) =>
      listTools(api, signal, search.trim() ? { query: search.trim() } : {}),
  });

  const apis = useQuery({
    queryKey: resourceKey(context, "tooling-apis-for-tool"),
    queryFn: ({ signal }) => listApis(api, signal),
  });

  const activeToolId =
    requestedToolId || tools.data?.items[0]?.tool_id || "";

  useEffect(() => {
    if (requestedApiId) setSelectedApiId(requestedApiId);
  }, [requestedApiId]);

  const effectiveApiId =
    selectedApiId || apis.data?.items[0]?.api_id || "";
  const selectedApi = apis.data?.items.find(
    (item) => item.api_id === effectiveApiId,
  );

  const detail = useQuery({
    queryKey: resourceKey(context, "tooling-tool-detail", activeToolId),
    enabled: Boolean(activeToolId),
    queryFn: ({ signal }) => getTool(api, activeToolId, signal),
  });

  const createTool = useMutation({
    mutationFn: (body: ToolRegistrationInput) => {
      const signature = JSON.stringify(body);
      if (registerKey.current?.signature !== signature) {
        registerKey.current = { signature, key: crypto.randomUUID() };
      }
      return registerTool(
        api,
        body,
        registerKey.current.key,
        new AbortController().signal,
      );
    },
    onSuccess: async (created) => {
      registerKey.current = null;
      setVerificationReport(null);
      setLastCall(null);
      await queryClient.invalidateQueries({
        queryKey: resourceKey(context, "tooling-tools"),
      });
      void navigate(
        `/T01?${new URLSearchParams({ tool: created.tool_id })}`,
      );
    },
  });

  const runVerify = useMutation({
    mutationFn: (toolId: string) =>
      verifyTool(
        api,
        toolId,
        crypto.randomUUID(),
        new AbortController().signal,
      ),
    onSuccess: async (report) => {
      setVerificationReport(report);
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: resourceKey(context, "tooling-tools"),
        }),
        queryClient.invalidateQueries({
          queryKey: resourceKey(context, "tooling-tool-detail", report.tool_id),
        }),
      ]);
    },
  });

  const runCall = useMutation({
    mutationFn: ({
      toolId,
      arguments: args,
    }: {
      toolId: string;
      arguments: Record<string, unknown>;
    }) => {
      const key = "ui-" + crypto.randomUUID();
      return callTool(
        api,
        toolId,
        { arguments: args, idempotency_key: key },
        key,
        new AbortController().signal,
      );
    },
    onSuccess: async (call) => {
      setLastCall(call);
      await queryClient.invalidateQueries({
        queryKey: resourceKey(context, "tooling-tool-detail", call.tool_id),
      });
    },
  });

  function submitTool(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (createTool.isPending) return;
    setSchemaError(null);
    const form = new FormData(event.currentTarget);
    let parsedSchema: Record<string, unknown>;
    try {
      const raw: unknown = JSON.parse(String(form.get("input_schema")));
      if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
        setSchemaError("输入 Schema 必须为 JSON 对象");
        return;
      }
      parsedSchema = raw as Record<string, unknown>;
    } catch (error) {
      setSchemaError(
        error instanceof Error ? error.message : "输入 Schema JSON 格式无效",
      );
      return;
    }
    const apiId = String(form.get("api_id")).trim() || null;
    createTool.mutate({
      name: String(form.get("name")).trim(),
      category: String(form.get("category")).trim(),
      system: String(form.get("system")).trim(),
      protocol: "REST",
      operation: String(form.get("operation")).trim(),
      mode: "Read",
      scope: String(form.get("scope")).trim(),
      resource_scope: String(form.get("resource_scope")).trim(),
      credential_ref: String(form.get("credential_ref")).trim(),
      input_schema: parsedSchema,
      api_id: apiId,
    });
  }

  function submitCall(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!activeToolId || runCall.isPending) return;
    setArgsError(null);
    const form = new FormData(event.currentTarget);
    let parsedArgs: Record<string, unknown>;
    try {
      const raw: unknown = JSON.parse(String(form.get("arguments")));
      if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
        setArgsError("调用参数必须为 JSON 对象");
        return;
      }
      parsedArgs = raw as Record<string, unknown>;
    } catch (error) {
      setArgsError(
        error instanceof Error ? error.message : "调用参数 JSON 格式无效",
      );
      return;
    }
    runCall.mutate({ toolId: activeToolId, arguments: parsedArgs });
  }

  const metrics = tools.data?.metrics;

  return (
    <div className="dev7">
      <PageHead
        title="工具与 MCP"
        breadcrumb={navigation?.breadcrumb}
        actions={
          <Link className="button" to="/T11">
            接口中心
          </Link>
        }
      />
      {navigation?.secondary}
      {metrics && (
        <Metrics
          items={[
            { label: "工具总数", value: String(metrics.tools) },
            { label: "受控写动作", value: String(metrics.controlled_actions) },
            { label: "协议数", value: String(metrics.protocols) },
            { label: "边界用例", value: String(metrics.boundary_cases) },
          ]}
        />
      )}
      <div className="section-space">
        <Panel title="登记只读 HTTP 工具">
          {createTool.isError && <ErrorPanel error={createTool.error} />}
          {schemaError && (
            <ErrorPanel error={new Error(schemaError)} />
          )}
          <form
            key={selectedApi?.api_id ?? "empty-api"}
            id="register-tool-form"
            onSubmit={submitTool}
          >
            <div className="form-grid">
              <label className="field">
                <span>绑定接口</span>
                <select
                  name="api_id"
                  value={effectiveApiId}
                  onChange={(event) => setSelectedApiId(event.target.value)}
                >
                  <option value="">不绑定接口</option>
                  {effectiveApiId && !selectedApi && (
                    <option value={effectiveApiId}>{effectiveApiId}</option>
                  )}
                  {(apis.data?.items ?? []).map((item) => (
                    <option key={item.api_id} value={item.api_id}>
                      {item.name} ({item.method} {item.path})
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>工具名称</span>
                <input
                  name="name"
                  required
                  maxLength={200}
                  defaultValue={
                    selectedApi
                      ? `${selectedApi.name} 工具`
                      : "M2 只读 HTTP 回显工具"
                  }
                />
              </label>
              <label className="field">
                <span>工具分类</span>
                <input
                  name="category"
                  required
                  maxLength={64}
                  defaultValue={selectedApi?.category ?? "测试工具"}
                />
              </label>
              <label className="field">
                <span>所属系统</span>
                <input
                  name="system"
                  required
                  maxLength={200}
                  defaultValue={selectedApi?.system ?? "LocalEchoHTTP"}
                />
              </label>
              <label className="field">
                <span>操作标识</span>
                <input
                  name="operation"
                  required
                  maxLength={256}
                  defaultValue={selectedApi?.operation_id ?? "m2EchoGet"}
                />
              </label>
              <label className="field">
                <span>权限范围 (Scope)</span>
                <input
                  name="scope"
                  required
                  maxLength={256}
                  defaultValue={selectedApi?.scope ?? "tool.echo.read"}
                />
              </label>
              <label className="field">
                <span>资源范围</span>
                <input
                  name="resource_scope"
                  required
                  maxLength={256}
                  defaultValue="organization:default"
                />
              </label>
              <label className="field">
                <span>凭证引用</span>
                <input
                  name="credential_ref"
                  required
                  maxLength={256}
                  defaultValue="cred:local:readonly-none"
                />
              </label>
              <label className="field full">
                <span>输入 Schema（JSON）</span>
                <textarea
                  name="input_schema"
                  rows={6}
                  required
                  spellCheck={false}
                  defaultValue={DEFAULT_INPUT_SCHEMA}
                />
              </label>
            </div>
            <div className="form-actions">
              <button
                className="button primary"
                type="submit"
                disabled={createTool.isPending || apis.isPending}
              >
                {createTool.isPending ? "正在登记" : "登记只读工具"}
              </button>
            </div>
          </form>
        </Panel>
      </div>
      <div className="grid-two section-space">
        <Panel title="工具目录">
          <div className="toolbar">
            <label className="search-field">
              <input
                type="search"
                aria-label="搜索工具"
                placeholder="按工具编号、名称或系统搜索"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            <button
              className="button"
              type="button"
              onClick={() => void tools.refetch()}
            >
              刷新
            </button>
          </div>
          {tools.isPending && <StatusPanel state="loading" />}
          {tools.isError && <ErrorPanel error={tools.error} />}
          {tools.data && (
            <div className="table-wrap">
              <table aria-label="工具列表">
                <thead>
                  <tr>
                    {[
                      "工具编号",
                      "名称",
                      "模式 / 协议",
                      "状态",
                      "绑定接口",
                      "操作",
                    ].map((header) => (
                      <th key={header} scope="col">
                        {header}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {tools.data.items.map((item) => (
                    <tr
                      key={item.tool_id}
                      className={
                        item.tool_id === activeToolId ? "active" : undefined
                      }
                    >
                      <td>
                        <code>{item.tool_id}</code>
                      </td>
                      <td>
                        <strong>{item.name}</strong>
                        <small>{item.system}</small>
                      </td>
                      <td>
                        {item.mode_label} · {item.protocol}
                      </td>
                      <td>
                        <Pill value={item.status_label} />
                      </td>
                      <td>
                        <code>{item.api_id ?? "未绑定"}</code>
                      </td>
                      <td>
                        <button
                          type="button"
                          className="text-button"
                          onClick={() => {
                            setVerificationReport(null);
                            setLastCall(null);
                            void navigate(
                              `/T01?${new URLSearchParams({ tool: item.tool_id })}`,
                            );
                          }}
                        >
                          查看详情
                        </button>
                      </td>
                    </tr>
                  ))}
                  {tools.data.items.length === 0 && (
                    <tr>
                      <td colSpan={6}>暂无已登记工具，请先在上方注册工具。</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
        <Panel title={detail.data ? `工具详情 · ${detail.data.name}` : "工具详情"}>
          {!activeToolId && (
            <StatusPanel state="empty">选择左侧工具查看详情并测试调用。</StatusPanel>
          )}
          {activeToolId && detail.isPending && <StatusPanel state="loading" />}
          {activeToolId && detail.isError && <ErrorPanel error={detail.error} />}
          {detail.data && (
            <>
              <div className="state-strip">
                <code>{detail.data.tool_id}</code>
                <Pill value={detail.data.status_label} />
                <Pill value={detail.data.mode_label} />
                <button
                  type="button"
                  className="button primary"
                  disabled={runVerify.isPending}
                  onClick={() => runVerify.mutate(detail.data.tool_id)}
                >
                  {runVerify.isPending ? "正在验证" : "连通验证并启用"}
                </button>
              </div>
              {runVerify.isError && <ErrorPanel error={runVerify.error} />}
              {verificationReport && (
                <div className="panel panel-pad" role="status">
                  <strong>验证结论：{verificationReport.conclusion}</strong>
                  <ul>
                    {verificationReport.cases.map((entry) => (
                      <li key={entry.case_code}>
                        <code>{entry.case_code}</code> · {entry.conclusion} ·
                        HTTP {entry.http_status ?? "—"} · {entry.check_result}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <Facts
                fields={{
                  工具编号: detail.data.tool_id,
                  绑定接口: detail.data.api_id ?? "未绑定",
                  权限范围: detail.data.scope,
                  资源范围: detail.data.resource_scope,
                  凭证引用: detail.data.credential_ref,
                  版本: `r${detail.data.revision}`,
                }}
              />
              <h3>输入 Schema</h3>
              <pre className="dev4-code">
                {JSON.stringify(detail.data.input_schema, null, 2)}
              </pre>
              <h3>直接测试调用</h3>
              {runCall.isError && <ErrorPanel error={runCall.error} />}
              {argsError && <ErrorPanel error={new Error(argsError)} />}
              <form
                key={detail.data.tool_id}
                id="call-tool-form"
                onSubmit={submitCall}
              >
                <label className="field">
                  <span>调用参数（JSON）</span>
                  <textarea
                    name="arguments"
                    rows={4}
                    required
                    spellCheck={false}
                    defaultValue={DEFAULT_CALL_ARGS}
                  />
                </label>
                <div className="form-actions">
                  <button
                    className="button primary"
                    type="submit"
                    disabled={runCall.isPending}
                  >
                    {runCall.isPending ? "正在调用" : "执行调用"}
                  </button>
                </div>
              </form>
              {lastCall && (
                <div className="panel panel-pad" role="status">
                  <strong>
                    调用回执：<code>{lastCall.call_id}</code> · {lastCall.outcome_label}
                    （HTTP {lastCall.http_status ?? "—"} · {lastCall.duration_ms ?? 0} ms）
                  </strong>
                  <pre className="dev4-code">
                    {JSON.stringify(lastCall.response, null, 2)}
                  </pre>
                </div>
              )}
              {detail.data.calls.length > 0 && (
                <>
                  <h3>最近调用记录</h3>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Call ID</th>
                          <th>结果</th>
                          <th>HTTP 状态</th>
                          <th>耗时</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.data.calls.map((call) => (
                          <tr key={call.call_id}>
                            <td>
                              <code>{call.call_id}</code>
                            </td>
                            <td>
                              <Pill value={call.outcome_label} />
                            </td>
                            <td>{call.http_status ?? "—"}</td>
                            <td>
                              {call.duration_ms === null
                                ? "—"
                                : `${call.duration_ms} ms`}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </>
          )}
        </Panel>
      </div>
    </div>
  );
}

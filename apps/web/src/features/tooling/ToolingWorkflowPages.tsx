import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import {
  ActionButton,
  ActionLink,
  EmptyState,
  Facts,
  Metrics,
  PageHead,
  Panel,
  RecordTable,
  SectionNav,
} from "../../components/screen";
import {
  callMcpTool,
  callTool,
  checkApiContract,
  discoverMcpCapabilities,
  getApi,
  getApiDocument,
  getTool,
  listApis,
  listApiVersions,
  listMcpCapabilities,
  listMcpServices,
  listTools,
  readMcpResource,
  saveMcpService,
  saveToolPolicy,
  saveToolSchema,
  verifyTool,
} from "./api";

const TOOL_SECTIONS = [
  { id: "T01", label: "工具与 MCP" },
  { id: "T02", label: "工具定义" },
  { id: "T03", label: "权限与写入约束" },
  { id: "T04", label: "调用验证" },
  { id: "T07", label: "MCP 配置" },
  { id: "T08", label: "MCP 发现" },
  { id: "T09", label: "MCP 调试" },
];

const API_SECTIONS = [
  { id: "T11", label: "接口中心" },
  { id: "T12", label: "接口详情" },
  { id: "T13", label: "接口文档" },
  { id: "T06", label: "接口调试" },
  { id: "T10", label: "接口版本与变更" },
];

function keyId(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

function useSelectedTool(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  toolParam: string | null,
) {
  const listQuery = useQuery({
    queryKey: resourceKey(context, "tooling-tools-selector"),
    queryFn: ({ signal }) => listTools(api, signal, {}),
  });
  const resolvedId = toolParam || listQuery.data?.items[0]?.tool_id || null;
  const detailQuery = useQuery({
    queryKey: resourceKey(context, "tooling-tool-detail", resolvedId),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => getTool(api, resolvedId!, signal),
  });
  return { listQuery, detailQuery, resolvedId };
}

function useSelectedApi(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  apiParam: string | null,
) {
  const listQuery = useQuery({
    queryKey: resourceKey(context, "tooling-apis-selector"),
    queryFn: ({ signal }) => listApis(api, signal, {}),
  });
  const resolvedId = apiParam || listQuery.data?.items[0]?.api_id || null;
  const detailQuery = useQuery({
    queryKey: resourceKey(context, "tooling-api-detail", resolvedId),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => getApi(api, resolvedId!, signal),
  });
  return { listQuery, detailQuery, resolvedId };
}

function useSelectedMcpService(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  serviceParam: string | null,
) {
  const listQuery = useQuery({
    queryKey: resourceKey(context, "mcp-services-list"),
    queryFn: ({ signal }) => listMcpServices(api, signal),
  });
  const resolvedId = serviceParam || listQuery.data?.[0]?.service_id || null;
  const service = listQuery.data?.find((item) => item.service_id === resolvedId) ?? null;
  return { listQuery, service, resolvedId };
}

export function ToolDefinitionPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { listQuery, detailQuery, resolvedId } = useSelectedTool(
    context,
    api,
    params.get("tool"),
  );
  const tool = detailQuery.data;

  const [schemaText, setSchemaText] = useState("{}");
  const [changeNote, setChangeNote] = useState("更新工具参数规则与必填项说明");
  const [parseError, setParseError] = useState<string | null>(null);

  useEffect(() => {
    if (!tool) return;
    setSchemaText(JSON.stringify(tool.input_schema, null, 2));
  }, [tool]);

  const saveMutation = useMutation({
    mutationFn: (parsedSchema: Record<string, unknown>) =>
      saveToolSchema(
        api,
        tool!.tool_id,
        tool!.revision,
        { input_schema: parsedSchema, change_note: changeNote.trim() },
        keyId("tool-schema"),
        new AbortController().signal,
      ),
    onSuccess: () => detailQuery.refetch(),
  });

  return (
    <>
      <PageHead
        title="工具定义"
        back={{ id: "T01", label: "工具与MCP" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#T03?tool=${encodeURIComponent(resolvedId)}`}
              label="配置权限与约束"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={TOOL_SECTIONS} currentId="T02" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择已登记工具">
          <label className="field">
            <span>工具</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/T02?tool=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.tool_id} value={item.tool_id}>
                  {item.name} ({item.protocol} · v{item.version})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {tool ? (
        <div className="configuration">
          <Panel title="工具元数据与发布字段">
            <Facts
              fields={{
                工具编号: tool.tool_id,
                协议与模式: `${tool.protocol} · ${tool.mode_label}`,
                所属系统: tool.system,
                当前版本: `v${tool.version} (rev ${tool.revision})`,
                状态: tool.status_label,
                验证状态: tool.verification_state,
              }}
            />
            {tool.published_fields.length > 0 ? (
              <RecordTable
                columns={[
                  { header: "字段名" },
                  { header: "类型" },
                  { header: "必填" },
                  { header: "约束条件" },
                ]}
                rows={tool.published_fields.map((field) => ({
                  cells: [
                    field.name,
                    field.type,
                    field.required ? "是" : "否",
                    field.constraint,
                  ],
                }))}
                target="T02"
              />
            ) : null}
          </Panel>

          <Panel title="编辑输入结构并保存草稿">
            <form
              className="form-grid one-column"
              onSubmit={(event) => {
                event.preventDefault();
                setParseError(null);
                try {
                  const parsed = JSON.parse(schemaText) as Record<string, unknown>;
                  saveMutation.mutate(parsed);
                } catch (err) {
                  setParseError(err instanceof Error ? err.message : "JSON 解析失败");
                }
              }}
            >
              <label className="field">
                <span>输入结构 (JSON Schema)</span>
                <textarea
                  rows={10}
                  value={schemaText}
                  onChange={(e) => setSchemaText(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>变更说明</span>
                <input
                  value={changeNote}
                  onChange={(e) => setChangeNote(e.target.value)}
                  required
                />
              </label>
              {parseError ? <p className="caption">{parseError}</p> : null}
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={saveMutation.isPending}
                >
                  {saveMutation.isPending ? "保存中..." : "按当前版本保存定义"}
                </button>
              </div>
            </form>
            {saveMutation.error ? <ErrorPanel error={saveMutation.error} /> : null}
          </Panel>
        </div>
      ) : null}
    </>
  );
}

export function ToolPolicyPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { listQuery, detailQuery, resolvedId } = useSelectedTool(
    context,
    api,
    params.get("tool"),
  );
  const tool = detailQuery.data;

  const [resourceScope, setResourceScope] = useState("");
  const [credentialRef, setCredentialRef] = useState("");
  const [writeMode, setWriteMode] = useState<"read_only" | "confirm_and_approval">(
    "read_only",
  );

  useEffect(() => {
    if (!tool) return;
    setResourceScope(tool.policy.resource_scope);
    setCredentialRef(tool.policy.credential_ref);
    setWriteMode(tool.policy.write_mode);
  }, [tool]);

  const policyMutation = useMutation({
    mutationFn: () =>
      saveToolPolicy(
        api,
        tool!.tool_id,
        tool!.revision,
        {
          resource_scope: resourceScope.trim(),
          credential_ref: credentialRef.trim(),
          write_mode: writeMode,
        },
        keyId("tool-policy"),
        new AbortController().signal,
      ),
    onSuccess: () => detailQuery.refetch(),
  });

  return (
    <>
      <PageHead
        title="权限与写入约束"
        back={{ id: "T02", label: "工具定义" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#T04?tool=${encodeURIComponent(resolvedId)}`}
              label="进入调用验证"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={TOOL_SECTIONS} currentId="T03" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择工具">
          <label className="field">
            <span>工具</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/T03?tool=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.tool_id} value={item.tool_id}>
                  {item.name} ({item.mode_label})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {tool ? (
        <div className="configuration">
          <Panel title="当前写入控制策略">
            <Facts
              fields={{
                写入模式: tool.policy.write_mode,
                需人工审批: tool.policy.approval_required ? "是" : "否",
                幂等键字段: tool.policy.idempotency_key_field,
                原结果回查机制: tool.policy.result_query,
                后置校验条件: tool.policy.postcondition,
                参数一致性要求: tool.policy.parameter_consistency,
              }}
            />
          </Panel>

          <Panel title="修改范围与凭证策略">
            <form
              className="form-grid one-column"
              onSubmit={(event) => {
                event.preventDefault();
                policyMutation.mutate();
              }}
            >
              <label className="field">
                <span>写入隔离策略</span>
                <select
                  value={writeMode}
                  onChange={(e) =>
                    setWriteMode(e.target.value as "read_only" | "confirm_and_approval")
                  }
                >
                  <option value="read_only">仅允许只读 (read_only)</option>
                  <option value="confirm_and_approval">
                    人工确认 + 审批单门禁 (confirm_and_approval)
                  </option>
                </select>
              </label>
              <label className="field">
                <span>允许资源范围</span>
                <input
                  value={resourceScope}
                  onChange={(e) => setResourceScope(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>凭据引用标识 (非明文密钥)</span>
                <input
                  value={credentialRef}
                  onChange={(e) => setCredentialRef(e.target.value)}
                  required
                />
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={policyMutation.isPending}
                >
                  {policyMutation.isPending ? "保存中..." : "更新权限策略"}
                </button>
              </div>
            </form>
            {policyMutation.error ? <ErrorPanel error={policyMutation.error} /> : null}
          </Panel>
        </div>
      ) : null}
    </>
  );
}

export function ToolVerificationPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { listQuery, detailQuery, resolvedId } = useSelectedTool(
    context,
    api,
    params.get("tool"),
  );
  const tool = detailQuery.data;

  const [argsText, setArgsText] = useState('{"store_id": "STORE-001"}');
  const [parseError, setParseError] = useState<string | null>(null);

  const verifyMutation = useMutation({
    mutationFn: () =>
      verifyTool(api, tool!.tool_id, keyId("tool-verify"), new AbortController().signal),
    onSuccess: () => detailQuery.refetch(),
  });

  const callMutation = useMutation({
    mutationFn: (parsedArgs: Record<string, unknown>) =>
      callTool(
        api,
        tool!.tool_id,
        { arguments: parsedArgs, idempotency_key: keyId("tool-call") },
        keyId("tool-call-req"),
        new AbortController().signal,
      ),
    onSuccess: () => detailQuery.refetch(),
  });

  return (
    <>
      <PageHead
        title="调用验证"
        back={{ id: "T03", label: "权限与写入约束" }}
      />
      <SectionNav items={TOOL_SECTIONS} currentId="T04" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择验证工具">
          <label className="field">
            <span>工具</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/T04?tool=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.tool_id} value={item.tool_id}>
                  {item.name} ({item.status_label})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {tool ? (
        <>
          <Panel
            title="边界测试集验证"
            action={
              <ActionButton
                action="verify-tool"
                label={verifyMutation.isPending ? "验证中..." : "执行全套边界验证"}
                primary
                onClick={() => verifyMutation.mutate()}
              />
            }
          >
            <Facts
              fields={{
                验证结论: tool.verification?.conclusion ?? tool.verification_state,
                通过数: String(tool.verification?.passed ?? 0),
                失败数: String(tool.verification?.failed ?? 0),
                待处理: String(tool.verification?.pending ?? 0),
              }}
            />
            {verifyMutation.error ? <ErrorPanel error={verifyMutation.error} /> : null}
            {tool.verification && tool.verification.cases.length > 0 ? (
              <RecordTable
                columns={[
                  { header: "用例编号" },
                  { header: "场景说明" },
                  { header: "HTTP 状态" },
                  { header: "结论", pill: true },
                  { header: "校验结果" },
                ]}
                rows={tool.verification.cases.map((c) => ({
                  cells: [
                    c.case_code,
                    c.scenario,
                    c.http_status ?? "-",
                    c.conclusion,
                    c.check_result,
                  ],
                }))}
                target="T04"
              />
            ) : null}
          </Panel>

          <Panel title="受控单次调用试跑">
            <form
              className="form-grid one-column"
              onSubmit={(event) => {
                event.preventDefault();
                setParseError(null);
                try {
                  const parsed = JSON.parse(argsText) as Record<string, unknown>;
                  callMutation.mutate(parsed);
                } catch (err) {
                  setParseError(err instanceof Error ? err.message : "JSON 格式错误");
                }
              }}
            >
              <label className="field">
                <span>调用参数 (JSON)</span>
                <textarea
                  rows={4}
                  value={argsText}
                  onChange={(e) => setArgsText(e.target.value)}
                  required
                />
              </label>
              {parseError ? <p className="caption">{parseError}</p> : null}
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={callMutation.isPending}
                >
                  {callMutation.isPending ? "调用中..." : "发起受控调用"}
                </button>
              </div>
            </form>
            {callMutation.data ? (
              <Facts
                fields={{
                  调用ID: callMutation.data.call_id,
                  CP03决策: `${callMutation.data.decision} (${callMutation.data.decision_reason})`,
                  执行结果: callMutation.data.outcome_label,
                }}
              />
            ) : null}
            {callMutation.error ? <ErrorPanel error={callMutation.error} /> : null}
          </Panel>
        </>
      ) : null}
    </>
  );
}

export function ApiDetailPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { listQuery, detailQuery, resolvedId } = useSelectedApi(
    context,
    api,
    params.get("api"),
  );
  const detail = detailQuery.data;

  return (
    <>
      <PageHead
        title="接口详情"
        back={{ id: "T11", label: "接口中心" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#T13?api=${encodeURIComponent(resolvedId)}`}
              label="查看接口文档"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={API_SECTIONS} currentId="T12" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择接口">
          <label className="field">
            <span>接口</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/T12?api=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.api_id} value={item.api_id}>
                  {item.method} {item.path} · {item.name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {detail ? (
        <>
          <Panel title="接口基本信息">
            <Facts
              fields={{
                接口名称: detail.name,
                请求方法与路径: `${detail.method} ${detail.path}`,
                OperationId: detail.operation_id,
                版本与阶段: `${detail.version} · ${detail.stage_label}`,
                方向: detail.direction_label,
                所属系统与项目: `${detail.system} / ${detail.project_name}`,
                默认权限范围: detail.scope,
                说明: detail.description,
              }}
            />
          </Panel>

          <Panel title="环境地址与已授予配额">
            {detail.environments.length > 0 ? (
              <RecordTable
                columns={[
                  { header: "环境" },
                  { header: "版本" },
                  { header: "范围" },
                  { header: "服务地址" },
                ]}
                rows={detail.environments.map((env) => ({
                  cells: [env.environment, env.version, env.scope, env.endpoint],
                }))}
                target="T12"
              />
            ) : (
              <p className="caption">暂无多环境端点明细。</p>
            )}
            {detail.grants.length > 0 ? (
              <RecordTable
                columns={[
                  { header: "调用方" },
                  { header: "环境" },
                  { header: "RPM 限流" },
                  { header: "日预算" },
                  { header: "状态", pill: true },
                ]}
                rows={detail.grants.map((g) => ({
                  cells: [g.consumer, g.environment, g.rpm, g.daily_budget, g.status_label],
                }))}
                target="T14"
              />
            ) : null}
          </Panel>
        </>
      ) : null}
    </>
  );
}

function SharedApiDocumentView({
  context,
  api,
  params,
  currentId,
  backId,
  backLabel,
  sections,
}: ScreenProps & {
  currentId: string;
  backId: string;
  backLabel: string;
  sections: { id: string; label: string }[];
}) {
  const navigate = useNavigate();
  const { listQuery, resolvedId } = useSelectedApi(context, api, params.get("api"));
  const [environment, setEnvironment] = useState("测试环境");

  const docQuery = useQuery({
    queryKey: resourceKey(context, "tooling-api-document", { resolvedId, environment }),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => getApiDocument(api, resolvedId!, environment, signal),
  });
  const doc = docQuery.data;

  return (
    <>
      <PageHead
        title="接口文档"
        back={{ id: backId, label: backLabel }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#T06?api=${encodeURIComponent(resolvedId)}`}
              label="进入接口调试"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={sections} currentId={currentId} />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择接口与环境">
          <div className="form-grid">
            <label className="field">
              <span>接口</span>
              <select
                value={resolvedId ?? ""}
                onChange={(e) =>
                  navigate(`/${currentId}?api=${encodeURIComponent(e.target.value)}`)
                }
              >
                {listQuery.data.items.map((item) => (
                  <option key={item.api_id} value={item.api_id}>
                    {item.method} {item.path} · {item.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>目标环境</span>
              <select
                value={environment}
                onChange={(e) => setEnvironment(e.target.value)}
              >
                <option value="测试环境">测试环境</option>
                <option value="生产环境">生产环境</option>
              </select>
            </label>
          </div>
        </Panel>
      ) : null}

      {docQuery.error ? <ErrorPanel error={docQuery.error} /> : null}

      {doc ? (
        <>
          <Panel title="OpenAPI 文档摘要">
            <Facts
              fields={{
                接口名称: doc.name,
                服务地址: doc.server_url,
                方法与路径: `${doc.method} ${doc.path}`,
                版本: doc.version,
                安全认证: doc.security.join(" / "),
                响应说明: doc.response_note,
              }}
            />
          </Panel>

          <Panel title="请求参数列表">
            {doc.request_fields.length > 0 ? (
              <RecordTable
                columns={[
                  { header: "字段" },
                  { header: "类型" },
                  { header: "必填" },
                  { header: "说明" },
                ]}
                rows={doc.request_fields.map((f) => ({
                  cells: [f.name, f.type, f.required ? "是" : "否", f.description],
                }))}
                target={currentId}
              />
            ) : (
              <p className="caption">当前接口无必填请求字段。</p>
            )}
          </Panel>
        </>
      ) : null}
    </>
  );
}

export function ApiDocToolPage(props: ScreenProps) {
  return (
    <SharedApiDocumentView
      {...props}
      currentId="T05"
      backId="T01"
      backLabel="工具与MCP"
      sections={TOOL_SECTIONS}
    />
  );
}

export function ApiDocumentPage(props: ScreenProps) {
  return (
    <SharedApiDocumentView
      {...props}
      currentId="T13"
      backId="T12"
      backLabel="接口详情"
      sections={API_SECTIONS}
    />
  );
}

export function ApiDebugPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { listQuery, detailQuery, resolvedId } = useSelectedApi(
    context,
    api,
    params.get("api"),
  );
  const [environment, setEnvironment] = useState("测试环境");
  const [bodyText, setBodyText] = useState("{}");
  const [parseError, setParseError] = useState<string | null>(null);

  const checkMutation = useMutation({
    mutationFn: (parsedBody: Record<string, unknown>) =>
      checkApiContract(
        api,
        resolvedId!,
        { environment, body: parsedBody },
        keyId("api-check"),
        new AbortController().signal,
      ),
  });

  return (
    <>
      <PageHead
        title="接口调试"
        back={{ id: "T11", label: "接口中心" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#T10?api=${encodeURIComponent(resolvedId)}`}
              label="查看版本变更"
              kind="button"
            />
          ) : null
        }
      />
      <SectionNav items={API_SECTIONS} currentId="T06" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择调试接口">
          <label className="field">
            <span>接口</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/T06?api=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.api_id} value={item.api_id}>
                  {item.method} {item.path} · {item.name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {detailQuery.data ? (
        <Panel title="请求结构在线校验与调试">
          <Facts
            fields={{
              当前接口: `${detailQuery.data.method} ${detailQuery.data.path}`,
              版本阶段: `${detailQuery.data.version} (${detailQuery.data.stage_label})`,
              范围: detailQuery.data.scope,
            }}
          />
          <form
            className="form-grid one-column"
            onSubmit={(event) => {
              event.preventDefault();
              setParseError(null);
              try {
                const parsed = JSON.parse(bodyText) as Record<string, unknown>;
                checkMutation.mutate(parsed);
              } catch (err) {
                setParseError(err instanceof Error ? err.message : "JSON 解析失败");
              }
            }}
          >
            <label className="field">
              <span>调试环境</span>
              <select value={environment} onChange={(e) => setEnvironment(e.target.value)}>
                <option value="测试环境">测试环境</option>
                <option value="开发环境">开发环境</option>
              </select>
            </label>
            <label className="field">
              <span>请求载荷 (JSON)</span>
              <textarea
                rows={6}
                value={bodyText}
                onChange={(e) => setBodyText(e.target.value)}
                required
              />
            </label>
            {parseError ? <p className="caption">{parseError}</p> : null}
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={checkMutation.isPending}
              >
                {checkMutation.isPending ? "校验中..." : "执行接口结构校验"}
              </button>
            </div>
          </form>
          {checkMutation.data ? (
            <Facts
              fields={{
                校验结果: checkMutation.data.ok ? "通过" : "未通过",
                结论说明: checkMutation.data.message,
                明细: checkMutation.data.details.join("；") || "无",
              }}
            />
          ) : null}
          {checkMutation.error ? <ErrorPanel error={checkMutation.error} /> : null}
        </Panel>
      ) : null}
    </>
  );
}

export function ApiVersionHistoryPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { listQuery, detailQuery, resolvedId } = useSelectedApi(
    context,
    api,
    params.get("api"),
  );
  const versionsQuery = useQuery({
    queryKey: resourceKey(context, "tooling-api-versions", resolvedId),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => listApiVersions(api, resolvedId!, signal),
  });

  const versions = versionsQuery.data ?? [];

  return (
    <>
      <PageHead
        title="接口版本与变更"
        back={{ id: "T11", label: "接口中心" }}
      />
      <SectionNav items={API_SECTIONS} currentId="T10" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择接口">
          <label className="field">
            <span>接口</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/T10?api=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.api_id} value={item.api_id}>
                  {item.method} {item.path} · {item.name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}
      {versionsQuery.error ? <ErrorPanel error={versionsQuery.error} /> : null}

      <Panel title="已发布版本变更记录">
        {versions.length > 0 ? (
          <RecordTable
            columns={[
              { header: "版本号" },
              { header: "登记时间" },
              { header: "变更人" },
              { header: "变更说明" },
              { header: "状态", pill: true },
            ]}
            rows={versions.map((ver) => ({
              cells: [ver.version, ver.registered_at, ver.actor, ver.change_note, ver.status],
            }))}
            target="T12"
          />
        ) : (
          <EmptyState
            title="暂无版本历史"
            description="该接口暂未记录多版本迭代。"
            onClear={() => versionsQuery.refetch()}
          />
        )}
      </Panel>
    </>
  );
}

export function McpServiceConfigPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const servicesQuery = useQuery({
    queryKey: resourceKey(context, "mcp-services-list"),
    queryFn: ({ signal }) => listMcpServices(api, signal),
  });

  const [name, setName] = useState("门店库存内部 MCP 服务");
  const [protocolVersion, setProtocolVersion] = useState("2025-03-26");
  const [transport, setTransport] = useState<"streamable_http" | "stdio">("streamable_http");
  const [endpoint, setEndpoint] = useState("http://127.0.0.1:8000/api/v1/mcp/store");
  const [credentialRef, setCredentialRef] = useState("cred.mcp.store.sim");
  const [scope, setScope] = useState<"PlatformShared" | "ProjectDedicated">("ProjectDedicated");
  const [testRole, setTestRole] = useState("senly.developer");

  const saveMutation = useMutation({
    mutationFn: () =>
      saveMcpService(
        api,
        {
          name: name.trim(),
          protocol_version: protocolVersion.trim(),
          transport,
          endpoint: endpoint.trim(),
          command: null,
          credential_ref: credentialRef.trim(),
          scope,
          test_role: testRole.trim(),
          supported_versions: [protocolVersion.trim()],
        },
        keyId("mcp-save"),
        new AbortController().signal,
      ),
    onSuccess: (created) => {
      servicesQuery.refetch();
      navigate(`/T08?service=${encodeURIComponent(created.service_id)}`);
    },
  });

  const services = servicesQuery.data ?? [];

  return (
    <>
      <PageHead
        title="MCP 服务配置"
        back={{ id: "T01", label: "工具与MCP" }}
        actions={
          <ActionLink href="#T08" label="前往能力发现" kind="button primary" />
        }
      />
      <SectionNav items={TOOL_SECTIONS} currentId="T07" />

      <div className="configuration">
        <Panel title="登记受控 MCP 服务">
          <form
            className="form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              saveMutation.mutate();
            }}
          >
            <label className="field">
              <span>服务名称</span>
              <input value={name} onChange={(e) => setName(e.target.value)} required />
            </label>
            <label className="field">
              <span>协议版本</span>
              <input
                value={protocolVersion}
                onChange={(e) => setProtocolVersion(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>传输方式</span>
              <select
                value={transport}
                onChange={(e) =>
                  setTransport(e.target.value as "streamable_http" | "stdio")
                }
              >
                <option value="streamable_http">Streamable HTTP</option>
                <option value="stdio">本地受控 Stdio</option>
              </select>
            </label>
            <label className="field">
              <span>可见范围</span>
              <select
                value={scope}
                onChange={(e) =>
                  setScope(e.target.value as "PlatformShared" | "ProjectDedicated")
                }
              >
                <option value="ProjectDedicated">项目专用</option>
                <option value="PlatformShared">平台共享</option>
              </select>
            </label>
            <label className="field field-full">
              <span>服务地址 (Endpoint)</span>
              <input
                value={endpoint}
                onChange={(e) => setEndpoint(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>凭据引用标识</span>
              <input
                value={credentialRef}
                onChange={(e) => setCredentialRef(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>调试身份</span>
              <input
                value={testRole}
                onChange={(e) => setTestRole(e.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={saveMutation.isPending}
              >
                {saveMutation.isPending ? "保存中..." : "保存配置并发现能力"}
              </button>
            </div>
          </form>
          {saveMutation.error ? <ErrorPanel error={saveMutation.error} /> : null}
        </Panel>

        <Panel title="已登记 MCP 服务列表">
          {servicesQuery.error ? <ErrorPanel error={servicesQuery.error} /> : null}
          {services.length > 0 ? (
            <RecordTable
              columns={[
                { header: "服务名称" },
                { header: "传输模式" },
                { header: "范围" },
                { header: "状态", pill: true },
              ]}
              rows={services.map((svc) => ({
                cells: [svc.name, svc.transport_label, svc.scope_label, svc.status],
                target: `/T08?service=${encodeURIComponent(svc.service_id)}`,
              }))}
              target="T08"
              onOpen={(row) => {
                if (row.target) navigate(row.target);
              }}
            />
          ) : (
            <p className="caption">暂无已配置的 MCP 服务。</p>
          )}
        </Panel>
      </div>
    </>
  );
}

export function McpDiscoveryPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { listQuery, service, resolvedId } = useSelectedMcpService(
    context,
    api,
    params.get("service"),
  );
  const capabilitiesQuery = useQuery({
    queryKey: resourceKey(context, "mcp-capabilities", resolvedId),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => listMcpCapabilities(api, resolvedId!, signal),
  });

  const discoverMutation = useMutation({
    mutationFn: () =>
      discoverMcpCapabilities(
        api,
        resolvedId!,
        keyId("mcp-discover"),
        new AbortController().signal,
      ),
    onSuccess: () => capabilitiesQuery.refetch(),
  });

  const capabilities = discoverMutation.data?.capabilities ?? capabilitiesQuery.data ?? [];

  return (
    <>
      <PageHead
        title="MCP 能力发现"
        back={{ id: "T07", label: "MCP 服务配置" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#T09?service=${encodeURIComponent(resolvedId)}`}
              label="打开调试控制台"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={TOOL_SECTIONS} currentId="T08" />

      {listQuery.data && listQuery.data.length > 0 ? (
        <Panel title="选择 MCP 服务">
          <label className="field">
            <span>MCP 服务</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/T08?service=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.map((item) => (
                <option key={item.service_id} value={item.service_id}>
                  {item.name} ({item.protocol_version})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {service ? (
        <Panel
          title="能力同步与清单"
          action={
            <ActionButton
              action="discover-mcp"
              label={discoverMutation.isPending ? "发现中..." : "立即发现远端能力"}
              primary
              onClick={() => discoverMutation.mutate()}
            />
          }
        >
          <Metrics
            items={[
              { label: "服务名称", value: service.name },
              { label: "协议兼容", value: service.compatible ? "兼容" : "待检查" },
              { label: "已发现能力", value: String(capabilities.length) },
              { label: "范围", value: service.scope_label },
            ]}
          />
          {discoverMutation.error ? <ErrorPanel error={discoverMutation.error} /> : null}
          {capabilities.length > 0 ? (
            <RecordTable
              columns={[
                { header: "类型" },
                { header: "能力标识" },
                { header: "标题" },
                { header: "只读约束" },
                { header: "说明" },
              ]}
              rows={capabilities.map((cap) => ({
                cells: [
                  cap.kind,
                  cap.name,
                  cap.title,
                  cap.read_only === null ? "-" : cap.read_only ? "只读" : "可写入(受控)",
                  cap.description,
                ],
                target: `/T09?service=${encodeURIComponent(service.service_id)}&tool=${encodeURIComponent(cap.name)}`,
              }))}
              target="T09"
              onOpen={(row) => {
                if (row.target) navigate(row.target);
              }}
            />
          ) : (
            <p className="caption">点击右上角按钮从 MCP 服务发现工具、资源与提示词。</p>
          )}
        </Panel>
      ) : null}
    </>
  );
}

export function McpConsolePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { listQuery, resolvedId } = useSelectedMcpService(
    context,
    api,
    params.get("service"),
  );
  const capabilitiesQuery = useQuery({
    queryKey: resourceKey(context, "mcp-capabilities", resolvedId),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => listMcpCapabilities(api, resolvedId!, signal),
  });

  const capabilities = capabilitiesQuery.data ?? [];
  const toolCaps = capabilities.filter((c) => c.kind === "Tool");
  const resourceCaps = capabilities.filter((c) => c.kind === "Resource");

  const [toolName, setToolName] = useState(params.get("tool") ?? "");
  const [argsText, setArgsText] = useState('{"store_id": "STORE-001"}');
  const [consent, setConsent] = useState(false);
  const [resourceUri, setResourceUri] = useState("");
  const [parseError, setParseError] = useState<string | null>(null);

  const effectiveTool = toolName || toolCaps[0]?.name || "";
  const effectiveUri = resourceUri || resourceCaps[0]?.resource_uri || "";

  const callMutation = useMutation({
    mutationFn: (parsedArgs: Record<string, unknown>) =>
      callMcpTool(
        api,
        resolvedId!,
        { tool: effectiveTool, arguments: parsedArgs, consent },
        keyId("mcp-call"),
        new AbortController().signal,
      ),
  });

  const resourceMutation = useMutation({
    mutationFn: () =>
      readMcpResource(
        api,
        resolvedId!,
        effectiveUri,
        keyId("mcp-res"),
        new AbortController().signal,
      ),
  });

  return (
    <>
      <PageHead
        title="MCP 调试控制台"
        back={{ id: "T08", label: "MCP 能力发现" }}
      />
      <SectionNav items={TOOL_SECTIONS} currentId="T09" />

      {listQuery.data && listQuery.data.length > 0 ? (
        <Panel title="目标 MCP 服务">
          <label className="field">
            <span>服务</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/T09?service=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.map((item) => (
                <option key={item.service_id} value={item.service_id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <div className="configuration">
        <Panel title="受控 MCP 工具调用">
          <form
            className="form-grid one-column"
            onSubmit={(event) => {
              event.preventDefault();
              setParseError(null);
              try {
                const parsed = JSON.parse(argsText) as Record<string, unknown>;
                callMutation.mutate(parsed);
              } catch (err) {
                setParseError(err instanceof Error ? err.message : "参数 JSON 无效");
              }
            }}
          >
            <label className="field">
              <span>工具名称</span>
              <input
                value={effectiveTool}
                onChange={(e) => setToolName(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>JSON 参数</span>
              <textarea
                rows={4}
                value={argsText}
                onChange={(e) => setArgsText(e.target.value)}
                required
              />
            </label>
            <label className="field checkbox">
              <input
                type="checkbox"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
              />
              <span>开发调试人员已知晓该调用影响并授权执行</span>
            </label>
            {parseError ? <p className="caption">{parseError}</p> : null}
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={callMutation.isPending || !resolvedId || !effectiveTool}
              >
                {callMutation.isPending ? "执行中..." : "调用 MCP 工具"}
              </button>
            </div>
          </form>
          {callMutation.data ? (
            <Facts
              fields={{
                调用ID: callMutation.data.call_id,
                CP03决策: `${callMutation.data.decision} (${callMutation.data.decision_reason})`,
                执行状态: callMutation.data.outcome_label,
                返回响应: JSON.stringify(callMutation.data.response),
              }}
            />
          ) : null}
          {callMutation.error ? <ErrorPanel error={callMutation.error} /> : null}
        </Panel>

        <Panel title="读取 MCP 受控资源">
          <form
            className="form-grid one-column"
            onSubmit={(event) => {
              event.preventDefault();
              if (resolvedId && effectiveUri) resourceMutation.mutate();
            }}
          >
            <label className="field">
              <span>资源 URI</span>
              <input
                value={effectiveUri}
                onChange={(e) => setResourceUri(e.target.value)}
                placeholder="例如 resource://..."
                required
              />
            </label>
            <div className="form-actions">
              <button
                type="submit"
                className="button"
                disabled={resourceMutation.isPending || !resolvedId || !effectiveUri}
              >
                {resourceMutation.isPending ? "读取中..." : "读取资源内容"}
              </button>
            </div>
          </form>
          {resourceMutation.data ? (
            <Facts
              fields={{
                标题: resourceMutation.data.title,
                类型: resourceMutation.data.mime_type,
                访问说明: resourceMutation.data.access_note,
                版本: resourceMutation.data.version,
              }}
            />
          ) : null}
          {resourceMutation.error ? <ErrorPanel error={resourceMutation.error} /> : null}
        </Panel>
      </div>
    </>
  );
}

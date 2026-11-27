import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Metrics, PageHead, Panel, Pill } from "../../components/screen";
import { listApis, registerApi } from "./api";
import type { ApiRegistrationInput, ApiView } from "./api";

export default function ApiCenterPage({
  api,
  context,
  navigation,
}: ScreenProps) {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [created, setCreated] = useState<ApiView | null>(null);
  const requestKey = useRef<{ signature: string; key: string } | null>(null);

  const apis = useQuery({
    queryKey: resourceKey(context, "tooling-apis", search.trim()),
    queryFn: ({ signal }) =>
      listApis(api, signal, search.trim() ? { query: search.trim() } : {}),
  });

  const register = useMutation({
    mutationFn: (body: ApiRegistrationInput) => {
      const signature = JSON.stringify(body);
      if (requestKey.current?.signature !== signature) {
        requestKey.current = { signature, key: crypto.randomUUID() };
      }
      return registerApi(
        api,
        body,
        requestKey.current.key,
        new AbortController().signal,
      );
    },
    onSuccess: async (view) => {
      requestKey.current = null;
      setCreated(view);
      await queryClient.invalidateQueries({
        queryKey: resourceKey(context, "tooling-apis"),
      });
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (register.isPending) return;
    const form = new FormData(event.currentTarget);
    const directionValue = String(form.get("direction"));
    const methodValue = String(form.get("method"));
    register.mutate({
      name: String(form.get("name")).trim(),
      category: String(form.get("category")).trim(),
      direction: directionValue === "Platform" ? "Platform" : "Enterprise",
      project_name: String(form.get("project_name")).trim(),
      system: String(form.get("system")).trim(),
      method:
        methodValue === "POST" ||
        methodValue === "PUT" ||
        methodValue === "PATCH" ||
        methodValue === "DELETE"
          ? methodValue
          : "GET",
      path: String(form.get("path")).trim(),
      operation_id: String(form.get("operation_id")).trim(),
      version: String(form.get("version")).trim(),
      scope: String(form.get("scope")).trim(),
      environment: String(form.get("environment")).trim(),
      description: String(form.get("description")).trim(),
    });
  }

  const metrics = apis.data?.metrics;

  return (
    <div className="dev7">
      <PageHead
        title="接口中心"
        breadcrumb={navigation?.breadcrumb}
        actions={
          <Link className="button primary" to="/T01">
            前往工具与 MCP
          </Link>
        }
      />
      {navigation?.secondary}
      {metrics && (
        <Metrics
          items={[
            { label: "接口总数", value: String(metrics.total) },
            { label: "平台提供", value: String(metrics.platform) },
            { label: "企业接入", value: String(metrics.enterprise) },
            { label: "待完善", value: String(metrics.attention) },
          ]}
        />
      )}
      <div className="section-space">
        <Panel title="登记只读 HTTP 接口">
          {register.isError && <ErrorPanel error={register.error} />}
          {created && (
            <div className="state-strip" role="status">
              <Pill value="已登记" />
              <span>
                已创建接口 <code>{created.api_id}</code> · {created.method}{" "}
                <code>{created.path}</code>
              </span>
              <Link
                className="button primary"
                to={`/T01?${new URLSearchParams({ api: created.api_id })}`}
              >
                以此接口创建工具
              </Link>
            </div>
          )}
          <form id="register-api-form" onSubmit={submit}>
            <div className="form-grid">
              <label className="field">
                <span>接口名称</span>
                <input
                  name="name"
                  required
                  maxLength={200}
                  defaultValue="M2 只读 HTTP 回显接口"
                />
              </label>
              <label className="field">
                <span>业务分类</span>
                <input
                  name="category"
                  required
                  maxLength={64}
                  defaultValue="测试工具"
                />
              </label>
              <label className="field">
                <span>来源方向</span>
                <select name="direction" defaultValue="Enterprise">
                  <option value="Enterprise">企业接入 (Enterprise)</option>
                  <option value="Platform">平台提供 (Platform)</option>
                </select>
              </label>
              <label className="field">
                <span>所属项目</span>
                <input
                  name="project_name"
                  required
                  maxLength={200}
                  defaultValue="M2 工作流联调"
                />
              </label>
              <label className="field">
                <span>所属系统</span>
                <input
                  name="system"
                  required
                  maxLength={200}
                  defaultValue="LocalEchoHTTP"
                />
              </label>
              <label className="field">
                <span>请求方法</span>
                <select name="method" defaultValue="GET">
                  <option value="GET">GET</option>
                  <option value="POST">POST</option>
                </select>
              </label>
              <label className="field">
                <span>接口路径 / URL</span>
                <input
                  name="path"
                  required
                  maxLength={500}
                  defaultValue="http://127.0.0.1:18443/__simulation/tools/echo"
                  placeholder="http://127.0.0.1:18443/__simulation/tools/echo"
                />
              </label>
              <label className="field">
                <span>操作标识</span>
                <input
                  name="operation_id"
                  required
                  maxLength={256}
                  defaultValue="m2EchoGet"
                />
              </label>
              <label className="field">
                <span>版本</span>
                <input
                  name="version"
                  required
                  maxLength={32}
                  defaultValue="1.0.0"
                />
              </label>
              <label className="field">
                <span>访问范围</span>
                <input
                  name="scope"
                  required
                  maxLength={256}
                  defaultValue="tool.echo.read"
                />
              </label>
              <label className="field">
                <span>环境</span>
                <input
                  name="environment"
                  required
                  maxLength={32}
                  defaultValue="开发环境"
                />
              </label>
              <label className="field">
                <span>说明</span>
                <input
                  name="description"
                  required
                  maxLength={2000}
                  defaultValue="里程碑2外部只读 HTTP 工具接口"
                />
              </label>
            </div>
            <div className="form-actions">
              <button
                className="button primary"
                type="submit"
                disabled={register.isPending}
              >
                {register.isPending ? "正在登记" : "登记接口"}
              </button>
            </div>
          </form>
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="已登记接口列表">
          <div className="toolbar">
            <label className="search-field">
              <input
                type="search"
                aria-label="搜索接口"
                placeholder="按名称、路径或系统搜索"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            <button
              className="button"
              type="button"
              onClick={() => void apis.refetch()}
            >
              刷新列表
            </button>
          </div>
          {apis.isPending && <StatusPanel state="loading" />}
          {apis.isError && <ErrorPanel error={apis.error} />}
          {apis.data && (
            <div className="table-wrap">
              <table aria-label="接口列表">
                <thead>
                  <tr>
                    {[
                      "接口编号",
                      "名称",
                      "方法 / 路径",
                      "所属系统",
                      "方向 / 阶段",
                      "访问范围",
                      "操作",
                    ].map((header) => (
                      <th key={header} scope="col">
                        {header}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {apis.data.items.map((item) => (
                    <tr key={item.api_id}>
                      <td>
                        <code>{item.api_id}</code>
                      </td>
                      <td>
                        <strong>{item.name}</strong>
                        <small>{item.operation_id}</small>
                      </td>
                      <td>
                        <code>
                          {item.method} {item.path}
                        </code>
                      </td>
                      <td>{item.system}</td>
                      <td>
                        <Pill value={item.direction_label} />{" "}
                        <Pill value={item.stage_label} />
                      </td>
                      <td>{item.scope}</td>
                      <td>
                        <Link
                          className="text-button"
                          to={`/T01?${new URLSearchParams({ api: item.api_id })}`}
                        >
                          注册为工具 →
                        </Link>
                      </td>
                    </tr>
                  ))}
                  {apis.data.items.length === 0 && (
                    <tr>
                      <td colSpan={7}>当前范围暂无已登记接口。</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}

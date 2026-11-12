import { Component, Suspense, lazy, useEffect, useMemo, useState } from "react";
import type { ComponentType, ReactNode } from "react";
import { HashRouter, Link, useLocation, useNavigate } from "react-router";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { useStore } from "zustand";
import {
  contextStore,
  queryClient,
  scopeIdentity,
  sameSessionScope,
} from "./context";
import type { ViewContext } from "./context";
import { screens, screenById } from "./catalog";
import { parseRoute, routeHref } from "./routes";
import { ApiClient } from "../lib/api";
import { ErrorPanel, StatusPanel } from "../components/States";
import { Dialog } from "../components/Dialog";
import { unsavedStore } from "./unsaved";
import type { Location } from "react-router";
import { semanticTokens } from "./tokens";
import { discoverable, objectIdentity } from "./object-context";
import { SessionScopePage } from "../features/identity/SessionScopePage";
import { useRunContext } from "../features/identity/useRunContext";
import "./theme.css";

export interface ScreenProps {
  context: ViewContext;
  api: ApiClient;
  params: URLSearchParams;
}
export type ScreenLoader = () => Promise<{
  default: ComponentType<ScreenProps>;
}>;
export type ScreenModules = Partial<Record<string, ScreenLoader>>;
export { contextStore } from "./context";

class ErrorBoundary extends Component<
  { children: ReactNode },
  { error: unknown }
> {
  state: { error: unknown } = { error: null };
  static getDerivedStateFromError(error: unknown) {
    return { error };
  }
  componentDidCatch() {
    /* 错误正文只在当前界面显示。 */
  }
  render() {
    return this.state.error === null ? (
      this.props.children
    ) : (
      <ErrorPanel error={this.state.error} />
    );
  }
}

function Workspace({
  api,
  modules,
  location,
}: {
  api: ApiClient;
  modules: ScreenModules;
  location: Location;
}) {
  const navigate = useNavigate();
  const route = useMemo(
    () => parseRoute(`#${location.pathname}${location.search}`),
    [location.pathname, location.search],
  );
  const screen = screenById.get(route.screen_id);
  const session = useQuery({
    queryKey: ["session"],
    queryFn: ({ signal }) => api.session(signal),
  });
  const [role, setRole] = useState("employee");
  const [organization, setOrganization] = useState("");
  const [environment, setEnvironment] = useState("");
  const [search, setSearch] = useState("");
  const [menu, setMenu] = useState(false);
  const [sessionError, setSessionError] = useState<unknown>(null);
  useEffect(
    () => api.subscribeAccessFailure(() => contextStore.replace(null, null)),
    [api],
  );
  const storedContext = useStore(contextStore.store, (state) => state.context);
  const run_id =
    session.data?.current_scope !== undefined &&
    /^R0[2-9]$/.test(route.screen_id)
      ? route.params.get("run")
      : null;
  const runContext = useRunContext(
    api,
    session.isError ? undefined : session.data,
    run_id,
  );
  const organizations = [
    ...new Set(
      session.data?.memberships.map((membership) => membership.organization_id),
    ),
  ];
  const organization_id =
    runContext.run?.organization_id ??
    session.data?.current_scope?.organization_id ??
    route.params.get("organization_id") ??
    (organization ||
      (organizations.length === 1 ? organizations[0] : "") ||
      "");
  const environments = [
    ...new Set(
      session.data?.capabilities
        .filter((capability) => capability.organization_id === organization_id)
        .map((capability) => capability.environment_id),
    ),
  ];
  const environment_id =
    runContext.run?.environment_id ??
    session.data?.current_scope?.environment_id ??
    route.params.get("environment_id") ??
    (environment || (environments.length === 1 ? environments[0] : "") || "");
  const requiresSelection = session.data?.current_scope === null && !run_id;
  const context =
    storedContext &&
    session.data &&
    storedContext.principal_id === session.data.principal.principal_id &&
    storedContext.policy_version === session.data.policy_version &&
    sameSessionScope(storedContext, session.data) &&
    !requiresSelection &&
    (!run_id || runContext.run !== null) &&
    storedContext.screen_id === route.screen_id &&
    storedContext.object_id === objectIdentity(route.screen_id, route.params) &&
    storedContext.organization_id === organization_id &&
    storedContext.environment_id === environment_id
      ? storedContext
      : null;
  useEffect(() => {
    if (
      !session.data ||
      !screen ||
      requiresSelection ||
      session.isError ||
      (run_id && !runContext.run) ||
      !organizations.includes(organization_id) ||
      !environments.includes(environment_id)
    ) {
      contextStore.replace(null, null);
      return;
    }
    contextStore.replace(session.data, {
      principal_id: session.data.principal.principal_id,
      policy_version: session.data.policy_version,
      environment_id,
      organization_id,
      screen_id: screen.screen_id,
      object_id: objectIdentity(screen.screen_id, route.params),
      object_version: route.params.get("version"),
      session_id: route.params.get("session"),
      scope_source: run_id ? "RUN" : "SESSION",
      ...scopeIdentity(session.data.current_scope),
    });
    return () => {
      contextStore.replace(null, null);
    };
  }, [
    session.data,
    screen,
    organization_id,
    environment_id,
    location.search,
    requiresSelection,
    run_id,
    runContext.run,
    session.isError,
  ]);
  useEffect(() => {
    const scope = session.data?.current_scope;
    if (!scope) return;
    const expires = new Date(scope.expires_at).getTime() - Date.now();
    const timer = setTimeout(
      () => {
        contextStore.replace(null, null);
        void queryClient.invalidateQueries({ queryKey: ["session"] });
      },
      Math.min(Math.max(expires, 0), 2147483647),
    );
    return () => clearTimeout(timer);
  }, [session.data?.current_scope]);
  const loader = modules[route.screen_id];
  const Page = useMemo(() => (loader ? lazy(loader) : null), [loader]);
  const visibleScreens = screens.filter(
    (item) =>
      discoverable(item.screen_id, role) &&
      (item.page_name.includes(search) ||
        item.screen_id.includes(search.toUpperCase())),
  );
  const changeScope = (key: string, value: string) => {
    const params = new URLSearchParams(route.params);
    params.set(key, value);
    if (key === "organization_id") params.delete("environment_id");
    navigate(routeHref(route.screen_id, params));
  };
  return (
    <>
      <a
        className="skip-link"
        href="#main-content"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("main-content")?.focus();
        }}
      >
        跳转到内容
      </a>
      <header className="topbar">
        <button
          type="button"
          aria-expanded={menu}
          aria-controls="main-navigation"
          onClick={() => setMenu(!menu)}
        >
          导航菜单
        </button>
        <Link to="/H01">Senly</Link>
        <label>
          工作台
          <select
            value={role}
            onChange={(event) => setRole(event.target.value)}
          >
            <option value="employee">业务工作台</option>
            <option value="developer">开发工作台</option>
            <option value="governance">管理工作台</option>
          </select>
        </label>
        <label>
          组织
          <select
            value={
              session.data?.current_scope?.organization_id ?? organization_id
            }
            disabled={session.data?.current_scope !== undefined}
            onChange={(event) => {
              setOrganization(event.target.value);
              setEnvironment("");
              changeScope("organization_id", event.target.value);
            }}
          >
            <option value="">请选择组织</option>
            {organizations.map((id) => (
              <option key={id}>{id}</option>
            ))}
          </select>
        </label>
        <label>
          环境
          <select
            value={
              session.data?.current_scope?.environment_id ?? environment_id
            }
            disabled={session.data?.current_scope !== undefined}
            onChange={(event) => {
              setEnvironment(event.target.value);
              changeScope("environment_id", event.target.value);
            }}
          >
            <option value="">请选择环境</option>
            {environments.map((id) => (
              <option key={id}>{id}</option>
            ))}
          </select>
        </label>
        {session.data && <Link to="/L02">选择组织与岗位</Link>}
        <span>{session.data?.principal.display_name}</span>
        <a href="/api/v1/auth/login">企业登录</a>
        {session.data && (
          <button
            type="button"
            onClick={() => {
              contextStore.replace(null, null);
              void api.logout(new AbortController().signal).then(() => {
                queryClient.clear();
              }, setSessionError);
            }}
          >
            退出会话
          </button>
        )}
      </header>
      <div className="workspace">
        <aside
          id="main-navigation"
          className={menu ? "navigation expanded" : "navigation"}
          aria-label="主导航"
        >
          <label>
            搜索页面
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <nav>
            {visibleScreens.map((item) => (
              <Link
                key={item.screen_id}
                to={routeHref(
                  item.screen_id,
                  new URLSearchParams(route.params),
                )}
                aria-current={
                  item.screen_id === route.screen_id ? "page" : undefined
                }
                onClick={() => setMenu(false)}
              >
                {item.page_name}
              </Link>
            ))}
          </nav>
          {visibleScreens.length === 0 && <StatusPanel state="empty" />}
        </aside>
        <main id="main-content" tabIndex={-1}>
          {session.isPending && <StatusPanel state="loading" />}
          {session.isError && <ErrorPanel error={session.error} />}
          {sessionError !== null && <ErrorPanel error={sessionError} />}
          {runContext.pending && <StatusPanel state="loading" />}
          {runContext.error !== null && <ErrorPanel error={runContext.error} />}
          {!screen && (
            <StatusPanel state="error">
              <p>当前页面未登记</p>
              <Link to="/H01">返回工作台</Link>
            </StatusPanel>
          )}
          {screen && <h1>{screen.page_name}</h1>}
          {session.data && route.screen_id === "L02" && (
            <SessionScopePage
              key={`${session.data.principal.principal_id}:${session.data.policy_version}`}
              api={api}
              session={session.data}
              refresh={() => session.refetch({ throwOnError: true })}
              selected={(current) => {
                contextStore.replace(null, null);
                queryClient.setQueryData(["session"], current);
                navigate("/W01");
              }}
            />
          )}
          {session.data && !context && !run_id && route.screen_id !== "L02" && (
            <StatusPanel state="denied">
              <p>请选择当前身份获准的组织、岗位与用途</p>
            </StatusPanel>
          )}
          {context && (
            <p className="permission-hint">
              当前权限依据策略版本 {context.policy_version}
              ，每次操作由服务端复验
              {context.scope_source === "RUN" &&
                `，任务所属组织 ${context.organization_id}`}
            </p>
          )}
          {context && screen?.primary_fr === "FR16" && (
            <StatusPanel state="waiting">
              <p>独立预测服务 INACTIVE</p>
            </StatusPanel>
          )}
          {context &&
            route.screen_id !== "L02" &&
            screen?.primary_fr !== "FR16" && (
              <ErrorBoundary key={`${context.request_epoch}`}>
                <Suspense fallback={<StatusPanel state="loading" />}>
                  {Page ? (
                    <Page context={context} api={api} params={route.params} />
                  ) : (
                    <section aria-label="当前功能接入状态">
                      <p>该业务功能等待对应开发任务接入</p>
                      <p>需求编号 {screen?.primary_fr}</p>
                    </section>
                  )}
                </Suspense>
              </ErrorBoundary>
            )}
        </main>
      </div>
    </>
  );
}

export function SenlyApplication({
  api,
  modules = {},
}: {
  api: ApiClient;
  modules?: ScreenModules;
}) {
  useEffect(
    () => () => {
      contextStore.replace(null, null);
      queryClient.clear();
    },
    [],
  );
  return (
    <div style={semanticTokens}>
      <QueryClientProvider client={queryClient}>
        <HashRouter>
          <ErrorBoundary>
            <NavigationGuard api={api} modules={modules} />
          </ErrorBoundary>
        </HashRouter>
      </QueryClientProvider>
    </div>
  );
}

function NavigationGuard({
  api,
  modules,
}: {
  api: ApiClient;
  modules: ScreenModules;
}) {
  const location = useLocation();
  const navigate = useNavigate();
  const [admitted, setAdmitted] = useState(location);
  const dirty = useStore(unsavedStore, (state) => state.forms.size > 0);
  const changed =
    location.pathname !== admitted.pathname ||
    location.search !== admitted.search;
  useEffect(() => {
    if (!dirty && changed) setAdmitted(location);
  }, [dirty, changed, location]);
  const keep = () =>
    navigate(`${admitted.pathname}${admitted.search}`, { replace: true });
  return (
    <>
      <Workspace api={api} modules={modules} location={admitted} />
      {dirty && changed && (
        <Dialog title="处理未保存编辑" close={keep}>
          <button type="button" onClick={keep}>
            继续保留本次编辑
          </button>
          <button type="button" onClick={() => setAdmitted(location)}>
            放弃编辑并离开
          </button>
        </Dialog>
      )}
    </>
  );
}

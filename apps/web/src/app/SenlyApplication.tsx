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
import { parseRoute } from "./routes";
import { ApiClient, ApiError } from "../lib/api";
import { useNotificationDelivery } from "./useNotificationDelivery";
import { ErrorPanel, StatusPanel } from "../components/States";
import { Dialog } from "../components/Dialog";
import { unsavedStore } from "./unsaved";
import type { Location } from "react-router";
import { semanticTokens } from "./tokens";
import { objectIdentity } from "./object-context";
import { SessionScopePage } from "../features/identity/SessionScopePage";
import { IdentityDirectoryPage } from "../features/identity/IdentityDirectoryPage";
import { IdentityDetailPage } from "../features/identity/IdentityDetailPage";
import {
  AccessRequestPage,
  AuthorizationChangePage,
  AuthorizationRolePage,
  CredentialReferencePage,
  ServiceIdentityPage,
} from "../features/identity/AccessGovernancePages";
import { ApiAccessPage } from "../features/identity/ApiAccessPage";
import ModelDirectoryPage from "../features/model_gateway/ModelDirectoryPage";
import ModelDetailPage from "../features/model_gateway/ModelDetailPage";
import { CasesDirectoryPage } from "../features/cases/CasesDirectoryPage";
import { CaseInvestigationPage } from "../features/cases/CaseInvestigationPage";
import { HandoffCreationPage } from "../features/cases/HandoffCreationPage";
import { HandoffReceiptPage } from "../features/cases/HandoffReceiptPage";
import { useRunContext } from "../features/identity/useRunContext";
import { PublicTermsPage } from "../features/context/TermsPage";
import {
  AccountPage,
  LoginPage,
  MissingPage,
  SystemSettingsPage,
} from "../features/identity/SessionPages";
import {
  PageHead,
  SecondaryNav,
  Sidebar,
  Topbar,
  icon,
  moduleIcon,
} from "../shell/ShellChrome";
import type { Workbench } from "../shell/navigation";
import { activeNav, crumbs, discoverable } from "../shell/navigation";
import "./theme.css";
import "../styles/prototype/prototype.css";

export interface ScreenProps {
  context: ViewContext;
  api: ApiClient;
  params: URLSearchParams;
  workbench: Workbench;
  navigation?: {
    breadcrumb: { id: string; label: string }[];
    secondary: ReactNode;
  };
}
export type ScreenLoader = () => Promise<{
  default: ComponentType<ScreenProps>;
}>;
export type ScreenModules = Partial<Record<string, ScreenLoader>>;
export { contextStore } from "./context";

export const screensWithOwnHeading = new Set([
  "A01",
  "A02",
  "B07",
  "B08",
  "B09",
  "B19",
  "B20",
  "B21",
  "B22",
  "B23",
  "B24",
  "B28",
  "C01",
  "C02",
  "C03",
  "C04",
  "C05",
  "C06",
  "C07",
  "C08",
  "C09",
  "C10",
  "C11",
  "C12",
  "C13",
  "D01",
  "D02",
  "D03",
  "D04",
  "D05",
  "D06",
  "D07",
  "D08",
  "D09",
  "D10",
  "D11",
  "D12",
  "D13",
  "D14",
  "D15",
  "E01",
  "E02",
  "E03",
  "F01",
  "F02",
  "F03",
  "F04",
  "F05",
  "F06",
  "F07",
  "F09",
  "F10",
  "F11",
  "F12",
  "F13",
  "F14",
  "G01",
  "G02",
  "G04",
  "G05",
  "G06",
  "G07",
  "G08",
  "H01",
  "H02",
  "I01",
  "I02",
  "I03",
  "I04",
  "I05",
  "I06",
  "I07",
  "I08",
  "I09",
  "I10",
  "I11",
  "I12",
  "I13",
  "I14",
  "I15",
  "I16",
  "I17",
  "I18",
  "J01",
  "J02",
  "J03",
  "J04",
  "J05",
  "J06",
  "J07",
  "J08",
  "K10",
  "K13",
  "K15",
  "K20",
  "L01",
  "L04",
  "L05",
  "L07",
  "L08",
  "L10",
  "L11",
  "L12",
  "L14",
  "L15",
  "L17",
  "L18",
  "M01",
  "M04",
  "N01",
  "N02",
  "N03",
  "N04",
  "N05",
  "N06",
  "N07",
  "N08",
  "N12",
  "N15",
  "N16",
  "O01",
  "O02",
  "O03",
  "O04",
  "O05",
  "P01",
  "P02",
  "P03",
  "P04",
  "P05",
  "P06",
  "P07",
  "P08",
  "P09",
  "P10",
  "Q01",
  "Q02",
  "Q03",
  "Q04",
  "R01",
  "R02",
  "R03",
  "R04",
  "R05",
  "R06",
  "R07",
  "R08",
  "R09",
  "S01",
  "S02",
  "S03",
  "S04",
  "S05",
  "S06",
  "T01",
  "T02",
  "T03",
  "T04",
  "T05",
  "T06",
  "T07",
  "T08",
  "T09",
  "T10",
  "T11",
  "T12",
  "T13",
  "T14",
  "U02",
  "U03",
  "U06",
  "U07",
  "U08",
  "U09",
  "V01",
  "V02",
  "V03",
  "V04",
  "V05",
  "V06",
  "W01",
  "W04",
  "W05",
  "W06",
  "W07",
  "W08",
  "W09",
  "W10",
  "W11",
  "W12",
  "W13",
  "W14",
  "X02",
  "X03",
  "Y01",
  "Y02",
  "Y03",
  "Y04",
  "Y05",
  "Y06",
  "Y07",
  "Y08",
  "Y09",
  "Y10",
  "Y11",
  "Y12",
  "Y13",
  "Y14",
  "Y15",
  "Y16",
  "Y17",
  "Y18",
  "Y19",
  "Y20",
  "Y21",
  "Y22",
  "Y23",
  "Z01",
  "Z02",
  "Z03",
  "Z04",
  "Z05",
  "Z06",
  "Z07",
  "Z08",
]);

export const screensWithOwnSecondaryNav = new Set([
  "B07",
  "B08",
  "B09",
  "B28",
  "C06",
  "C07",
  "C08",
  "C09",
  "D02",
  "D03",
  "D05",
  "D06",
  "D07",
  "D09",
  "D10",
  "D11",
  "D12",
  "D13",
  "D14",
  "D15",
  "F01",
  "F02",
  "F04",
  "F06",
  "F09",
  "F10",
  "F11",
  "F12",
  "F14",
  "G01",
  "G02",
  "G06",
  "G08",
  "H02",
  "I16",
  "I17",
  "I18",
  "J01",
  "J02",
  "J03",
  "J04",
  "J05",
  "J06",
  "J07",
  "J08",
  "L04",
  "L14",
  "L15",
  "M01",
  "M04",
  "N12",
  "N15",
  "N16",
  "P07",
  "P08",
  "P09",
  "P10",
  "Q01",
  "Q02",
  "Q03",
  "Q04",
  "R01",
  "R02",
  "R03",
  "R04",
  "R06",
  "R07",
  "R08",
  "R09",
  "S02",
  "T01",
  "T02",
  "T03",
  "T04",
  "T05",
  "T06",
  "T07",
  "T08",
  "T09",
  "T10",
  "T11",
  "T12",
  "T13",
  "U02",
  "U03",
  "U06",
  "U07",
  "U08",
  "U09",
  "V01",
  "V02",
  "V03",
  "V04",
  "V05",
  "V06",
  "W06",
  "W07",
  "W08",
  "W09",
  "W10",
  "W11",
  "W14",
  "Y22",
  "Y23",
  "Z01",
  "Z02",
  "Z03",
  "Z04",
  "Z05",
  "Z06",
  "Z07",
  "Z08",
]);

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
  const publicPage = ["L01", "L06"].includes(route.screen_id);
  const accountPage = ["X01", "X04"].includes(route.screen_id);
  const standalonePage = publicPage || accountPage;
  const session = useQuery({
    queryKey: ["session"],
    queryFn: ({ signal }) => api.session(signal),
    refetchInterval: 3000,
    refetchIntervalInBackground: true,
  });
  const unauthorized =
    session.error instanceof ApiError && session.error.status === 401;
  const signedIn = session.isSuccess;
  const showPublicTerms =
    route.screen_id === "L05" &&
    (unauthorized || (signedIn && session.data.current_scope === null));
  useEffect(() => {
    if (location.pathname !== "/" || location.search) return;
    if (unauthorized) {
      navigate("/L01", { replace: true });
    } else if (signedIn && session.data.current_scope === null) {
      navigate("/L02", { replace: true });
    }
  }, [
    location.pathname,
    location.search,
    navigate,
    session.data,
    signedIn,
    unauthorized,
  ]);
  const notificationDelivery = useNotificationDelivery(
    api,
    session.isError ? undefined : session.data,
  );
  const [role, setRole] = useState<Workbench>(() => {
    const previous = window.sessionStorage.getItem("senly.workbench");
    return previous === "developer" || previous === "governance"
      ? previous
      : "employee";
  });
  const [search, setSearch] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => window.sessionStorage.getItem("senly.sidebar.collapsed") === "true",
  );
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [notificationExportDenial, setNotificationExportDenial] = useState<{
    locationKey: string;
    principalId: string;
    scopeId: string;
    error: ApiError;
  } | null>(null);
  const principalId = session.data?.principal.principal_id;
  const scopeId = session.data?.current_scope?.scope_id;
  const visibleExportDenial =
    signedIn &&
    route.screen_id === "L04" &&
    notificationExportDenial?.locationKey === location.key &&
    notificationExportDenial.principalId === principalId &&
    notificationExportDenial.scopeId === scopeId
      ? notificationExportDenial.error
      : null;
  useEffect(() => {
    setMobileMenuOpen(false);
  }, [route.screen_id, location.pathname, location.search]);
  useEffect(() => {
    document.body.classList.toggle("compact", sidebarCollapsed);
    return () => document.body.classList.remove("compact");
  }, [sidebarCollapsed]);
  useEffect(() => {
    document.body.classList.toggle("mobile-open", mobileMenuOpen);
    return () => document.body.classList.remove("mobile-open");
  }, [mobileMenuOpen]);
  useEffect(() => {
    document.body.classList.toggle("auth-page", route.screen_id === "L01");
    document.body.classList.toggle(
      "hey-launcher-page",
      /^Y/.test(route.screen_id) && !["Y22", "Y23"].includes(route.screen_id),
    );
    document.title = screen ? `Senly · ${screen.page_name}` : "Senly · 工作台";
    return () => {
      document.body.classList.remove("auth-page", "hey-launcher-page");
    };
  }, [route.screen_id, screen]);
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchOpen(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
  useEffect(
    () =>
      api.subscribeAccessFailure((error) => {
        if (
          route.screen_id === "L04" &&
          principalId &&
          scopeId &&
          error.status === 403 &&
          error.envelope.code.startsWith("NOTIFICATION_EXPORT_")
        ) {
          setNotificationExportDenial({
            locationKey: location.key,
            principalId,
            scopeId,
            error,
          });
        }
        contextStore.replace(null, null);
      }),
    [api, location.key, principalId, route.screen_id, scopeId],
  );
  const storedContext = useStore(contextStore.store, (state) => state.context);
  const run_id =
    session.data?.current_scope !== undefined &&
    (/^R0[2-9]$/.test(route.screen_id) ||
      route.screen_id === "L07" ||
      route.screen_id === "L17")
      ? ((route.screen_id === "R09" ? route.params.get("devrun") : null) ??
        route.params.get("run"))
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
    (organizations.length === 1 ? organizations[0] : "") ??
    "";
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
    (environments.length === 1 ? environments[0] : "") ??
    "";
  const requiresSelection = session.data?.current_scope === null && !run_id;
  const context =
    storedContext &&
    !standalonePage &&
    !session.isError &&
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
      standalonePage ||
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
    standalonePage,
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
  const projectTriggers =
    route.screen_id === "F08" && route.params.has("project");
  const Page = useMemo(() => (loader ? lazy(loader) : null), [loader]);
  const workbench = role;
  const visibleScreens = screens.filter(
    (item) =>
      discoverable(item.screen_id, workbench) &&
      (item.page_name.includes(search) ||
        item.screen_id.includes(search.toUpperCase())),
  );
  const workspaceShellV9 =
    route.screen_id === "H01" ||
    (workbench === "employee" &&
      ["W01", "W06", "W12", "W10"].includes(route.screen_id))
      ? workbench
      : undefined;
  return (
    <>
      <a
        className="skip"
        href="#content"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("content")?.focus();
        }}
      >
        跳转到内容
      </a>
      <Sidebar
        role={workbench}
        currentId={activeNav(route.screen_id, workbench)}
      />
      <div className="workspace">
        <Topbar
          role={workbench}
          onRoleChange={(next) => {
            window.sessionStorage.setItem("senly.workbench", next);
            setRole(next);
          }}
          authenticated={signedIn}
          displayName={signedIn ? session.data.principal.display_name : ""}
          organizationLabel={
            session.data?.current_scope?.organization_id ?? organization_id
          }
          onSearch={() => setSearchOpen(true)}
          onLogin={() => navigate("/L01")}
          onAccount={() => navigate("/X04")}
          onNotifications={() => navigate("/L04")}
          menuOpen={
            window.innerWidth <= 960 ? mobileMenuOpen : !sidebarCollapsed
          }
          onToggleMenu={() => {
            if (window.innerWidth <= 960) {
              setMobileMenuOpen((current) => !current);
              return;
            }
            setSidebarCollapsed((current) => {
              const next = !current;
              window.sessionStorage.setItem(
                "senly.sidebar.collapsed",
                String(next),
              );
              return next;
            });
          }}
        />
        <main
          id="content"
          tabIndex={-1}
          data-page={route.screen_id}
          data-workspace-shell-v9={workspaceShellV9}
          data-workspace-section-v9={
            workspaceShellV9 ? route.screen_id : undefined
          }
        >
          {session.isPending && <StatusPanel state="loading" />}
          {notificationDelivery.error !== null && (
            <section aria-label="通知连接状态">
              <ErrorPanel error={notificationDelivery.error} />
              <div className="actions">
                <button
                  type="button"
                  className="button"
                  onClick={notificationDelivery.readOriginal}
                >
                  查询原送达结果
                </button>
                <button
                  type="button"
                  className="button"
                  onClick={notificationDelivery.reconnect}
                >
                  重新连接通知
                </button>
              </div>
            </section>
          )}
          {session.isError && !publicPage && !showPublicTerms && (
            <ErrorPanel error={session.error} />
          )}
          {runContext.pending && <StatusPanel state="loading" />}
          {runContext.error !== null && <ErrorPanel error={runContext.error} />}
          {runContext.run && !context && (
            <StatusPanel state="denied">
              <p>
                {route.screen_id === "L17"
                  ? "当前没有原请求核查权限"
                  : "当前没有任务访问权限"}
              </p>
            </StatusPanel>
          )}
          {!screen && (
            <StatusPanel state="error">
              <p>当前页面未登记</p>
              <Link to="/H01">返回工作台</Link>
            </StatusPanel>
          )}
          {screen &&
            !projectTriggers &&
            !screensWithOwnHeading.has(route.screen_id) && (
              <PageHead
                title={
                  route.screen_id === "L06" ? "页面未找到" : screen.page_name
                }
                breadcrumb={crumbs(route.screen_id, workbench)}
              />
            )}
          {!projectTriggers &&
            !screensWithOwnSecondaryNav.has(route.screen_id) && (
              <SecondaryNav
                role={workbench}
                currentId={route.screen_id}
                params={route.params}
              />
            )}
          {route.screen_id === "L01" && (
            <LoginPage navigation={{ breadcrumb: crumbs("L01", workbench) }} />
          )}
          {showPublicTerms && <PublicTermsPage />}
          {route.screen_id === "L06" && <MissingPage />}
          {session.data && !session.isError && route.screen_id === "X01" && (
            <SystemSettingsPage />
          )}
          {session.data && !session.isError && route.screen_id === "X04" && (
            <AccountPage api={api} />
          )}
          {signedIn && route.screen_id === "L02" && (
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
          {visibleExportDenial !== null && (
            <>
              {!context && (
                <PageHead
                  title="通知中心"
                  breadcrumb={crumbs("L04", workbench)}
                />
              )}
              <ErrorPanel error={visibleExportDenial} />
              <button
                type="button"
                className="button"
                onClick={() => window.location.reload()}
              >
                重新读取通知
              </button>
            </>
          )}
          {visibleExportDenial === null &&
            session.data &&
            !context &&
            !run_id &&
            !standalonePage &&
            !showPublicTerms &&
            route.screen_id !== "L02" && (
              <StatusPanel state="denied">
                <p>请选择当前身份获准的组织、岗位与用途</p>
                <Link to="/L02">选择组织与岗位</Link>
              </StatusPanel>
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
                    <Page
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                      navigation={{
                        breadcrumb: crumbs(route.screen_id, workbench),
                        secondary: (
                          <SecondaryNav
                            role={workbench}
                            currentId={route.screen_id}
                            params={route.params}
                          />
                        ),
                      }}
                    />
                  ) : route.screen_id === "M01" ? (
                    <ModelDirectoryPage
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "M04" ? (
                    <ModelDetailPage
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : ["G01", "G02"].includes(route.screen_id) ? (
                    <IdentityDirectoryPage
                      key={context.request_epoch}
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "G03" ? (
                    <IdentityDetailPage
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "G04" ? (
                    <AuthorizationRolePage
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "G05" ? (
                    <ServiceIdentityPage
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "G06" ? (
                    <CredentialReferencePage
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                      navigation={{
                        breadcrumb: crumbs(route.screen_id, workbench),
                        secondary: (
                          <SecondaryNav
                            role={workbench}
                            currentId={route.screen_id}
                            params={route.params}
                          />
                        ),
                      }}
                    />
                  ) : route.screen_id === "G07" ? (
                    <AuthorizationChangePage
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "L08" ? (
                    <AccessRequestPage
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "T14" ? (
                    <ApiAccessPage
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "C10" ? (
                    <CasesDirectoryPage
                      key={context.request_epoch}
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "C11" ? (
                    <CaseInvestigationPage
                      key={context.request_epoch}
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "C12" ? (
                    <HandoffCreationPage
                      key={context.request_epoch}
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
                  ) : route.screen_id === "C13" ? (
                    <HandoffReceiptPage
                      key={context.request_epoch}
                      context={context}
                      api={api}
                      params={route.params}
                      workbench={workbench}
                    />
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
      {searchOpen && (
        <Dialog title="搜索" close={() => setSearchOpen(false)}>
          <label className="search-field large-search">
            {icon("search")}
            <input
              id="dialog-search"
              type="search"
              aria-label="搜索页面"
              placeholder="搜索应用、知识、任务与功能"
              value={search}
              autoFocus
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <div id="search-results">
            <div className="search-results">
              <p className="caption">
                {search ? `${visibleScreens.length} 项结果` : "常用功能"}
              </p>
              {visibleScreens.slice(0, 12).map((item) => (
                <Link
                  className="search-result"
                  key={item.screen_id}
                  to={`/${item.screen_id}`}
                  onClick={() => setSearchOpen(false)}
                >
                  {moduleIcon(item.screen_id)}
                  <span>
                    {item.page_name}
                    <small>{item.module}</small>
                  </span>
                  <span>→</span>
                </Link>
              ))}
            </div>
          </div>
        </Dialog>
      )}
      <div id="toast" role="status" aria-live="polite" />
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
          <div className="form-actions">
            <button type="button" className="button primary" onClick={keep}>
              继续保留本次编辑
            </button>
            <button
              type="button"
              className="button"
              onClick={() => setAdmitted(location)}
            >
              放弃编辑并离开
            </button>
          </div>
        </Dialog>
      )}
      <div id="toast" role="status" aria-live="polite" />
    </>
  );
}

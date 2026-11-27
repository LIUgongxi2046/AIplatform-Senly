import { createElement } from "react";
import type { ComponentType } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenModules, ScreenProps } from "../../app/SenlyApplication";
import { contextStore, queryClient } from "../../app/context";
import { StatusPanel } from "../../components/States";

async function directoryLoader(): Promise<{
  default: ComponentType<ScreenProps>;
}> {
  const { IdentityDirectoryPage } = await import("./IdentityDirectoryPage");
  return {
    default: (props: ScreenProps) =>
      createElement(IdentityDirectoryPage, {
        key: props.context.request_epoch,
        ...props,
      }),
  };
}

async function sessionScopeLoader(): Promise<{
  default: ComponentType<ScreenProps>;
}> {
  const { SessionScopePage } = await import("./SessionScopePage");
  return {
    default: function SessionScopeScreen({ api }: ScreenProps) {
      const navigate = useNavigate();
      const session = useQuery({
        queryKey: ["session"],
        queryFn: ({ signal }) => api.session(signal),
        refetchInterval: 3000,
        refetchIntervalInBackground: true,
      });
      if (!session.data) {
        return createElement(StatusPanel, { state: "loading" });
      }
      return createElement(SessionScopePage, {
        api,
        session: session.data,
        refresh: () => session.refetch({ throwOnError: true }),
        selected: (current) => {
          contextStore.replace(null, null);
          queryClient.setQueryData(["session"], current);
          navigate("/W01");
        },
      });
    },
  };
}

export const screens: ScreenModules = {
  L01: () =>
    import("./SessionPages").then((module) => ({ default: module.LoginPage })),
  L02: sessionScopeLoader,
  L06: () =>
    import("./SessionPages").then((module) => ({ default: module.MissingPage })),
  X01: () =>
    import("./SessionPages").then((module) => ({
      default: module.SystemSettingsPage,
    })),
  X04: () =>
    import("./SessionPages").then((module) => ({ default: module.AccountPage })),
  L08: () =>
    import("./IdentityManagementScreens").then((module) => ({
      default: module.AccessRequestScreen,
    })),
  T14: () =>
    import("./ApiAccessPage").then((module) => ({
      default: module.ApiAccessPage,
    })),
  G01: directoryLoader,
  G02: directoryLoader,
  G03: () =>
    import("./IdentityDetailPage").then((module) => ({
      default: module.IdentityDetailPage,
    })),
  G04: () =>
    import("./IdentityManagementScreens").then((module) => ({
      default: module.RoleAuthorizationScreen,
    })),
  G05: () =>
    import("./IdentityManagementScreens").then((module) => ({
      default: module.ServiceIdentityConfigScreen,
    })),
  G06: () =>
    import("./IdentityManagementScreens").then((module) => ({
      default: module.CredentialReferenceScreen,
    })),
  G07: () =>
    import("./IdentityManagementScreens").then((module) => ({
      default: module.AuthorizationChangeScreen,
    })),
  G08: () =>
    import("./WorkspaceCollaborationPage").then((module) => ({
      default: module.WorkspaceCollaborationPage,
    })),
};

import { createStore } from "zustand/vanilla";
import { QueryClient } from "@tanstack/react-query";
import type { SessionScope, SessionView } from "@senly/contracts/core";
import type { ApiClient } from "../lib/api";

export interface SessionScopeIdentity {
  scope_id: string | null;
  scope_version: string | null;
  membership_id: string | null;
  position_id: string | null;
  purpose: string | null;
}

export interface ViewContext extends Partial<SessionScopeIdentity> {
  route_search?: string;
  scope_source?: "SESSION" | "RUN";
  principal_id: string;
  environment_id: string;
  organization_id: string;
  organization_names?: Readonly<Record<string, string>>;
  policy_version: string;
  screen_id: string;
  object_id: string | null;
  object_version: string | null;
  session_id: string | null;
  request_epoch: number;
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: false, networkMode: "always", refetchOnWindowFocus: false, refetchOnReconnect: true },
    mutations: { retry: false, networkMode: "always" },
  },
});

export function membershipName(session: SessionView | undefined, id: string) {
  return session?.memberships.find(item => item.organization_id === id)?.organization_name
    ?? "暂无组织名称";
}

export function organizationName(context: ViewContext, id = context.organization_id) {
  return context.organization_names?.[id] ?? "暂无组织名称";
}

export function resourceKey(
  context: ViewContext,
  resource: string,
  filters: unknown = null,
) {
  return [
    "scope",
    context.principal_id,
    context.environment_id,
    context.organization_id,
    context.policy_version,
    resource,
    context.object_id,
    context.object_version,
    context.session_id,
    context.scope_id ?? null,
    context.scope_version ?? null,
    context.membership_id ?? null,
    context.position_id ?? null,
    context.purpose ?? null,
    context.scope_source ?? "SESSION",
    filters,
    ...(context.route_search !== undefined && !sharedResources.has(resource)
      ? [context.screen_id, context.route_search] : []),
  ] as const;
}

const sharedResources = new Set([
  "project-directory", "project-configuration", "application-workflow", "quality-datasets", "quality-evaluators",
  "quality-directory", "quality-evaluation", "quality-published-datasets", "quality-published-evaluators",
]);

export function sessionForView(api: ApiClient, context: ViewContext, signal: AbortSignal) {
  signal.throwIfAborted();
  const current = contextStore.store.getState();
  if (current.context === context && current.session && sameSessionScope(context, current.session))
    return Promise.resolve(current.session);
  return api.session(signal);
}

export function sameContext(left: ViewContext, right: ViewContext) {
  return Object.keys({ ...left, ...right }).every(
    (key) => left[key as keyof ViewContext] === right[key as keyof ViewContext],
  );
}

export function scopeIdentity(
  scope: SessionScope | null | undefined,
): SessionScopeIdentity {
  return {
    scope_id: scope?.scope_id ?? null,
    scope_version: scope?.scope_version ?? null,
    membership_id: scope?.membership_id ?? null,
    position_id: scope?.position_id ?? null,
    purpose: scope?.purpose ?? null,
  };
}

export function sameSessionScope(context: ViewContext, session: SessionView) {
  const current = scopeIdentity(session.current_scope);
  const scope = session.current_scope;
  return (
    (scope == null ||
      (scope.policy_version === context.policy_version &&
        (context.scope_source === "RUN" ||
          (scope.environment_id === context.environment_id &&
            scope.organization_id === context.organization_id)))) &&
    Object.keys(current).every(
      (key) =>
        current[key as keyof SessionScopeIdentity] ===
        (context[key as keyof SessionScopeIdentity] ?? null),
    )
  );
}

export function createContextStore(client: QueryClient = queryClient) {
  const cleanups = new Set<() => void>();
  let epoch = 0;
  const store = createStore<{
    context: ViewContext | null;
    session: SessionView | null;
  }>(() => ({ context: null, session: null }));
  return {
    store,
    registerCleanup(cleanup: () => void) {
      cleanups.add(cleanup);
      return () => {
        cleanups.delete(cleanup);
      };
    },
    replace(
      session: SessionView | null,
      context: Omit<ViewContext, "request_epoch"> | null,
    ) {
      const previous = store.getState();
      const old = previous.context;
      const sameSessionIdentity =
        !!previous.session &&
        !!session &&
        previous.session.principal.principal_id === session.principal.principal_id &&
        previous.session.policy_version === session.policy_version;
      const sameAccess = !!context && !!old && sameSessionIdentity &&
        old.principal_id === context.principal_id && old.policy_version === context.policy_version &&
        old.organization_id === context.organization_id && old.environment_id === context.environment_id &&
        old.scope_source === context.scope_source && old.session_id === context.session_id &&
        sameSessionScope(old, session) && sameSessionScope({...context, request_epoch: epoch}, session);
      if (sameAccess && sameContext(old, {...context, request_epoch: old.request_epoch})) return;
      ++epoch;
      for (const cleanup of cleanups) cleanup();
      if (!sameAccess) {
        void client.cancelQueries({ queryKey: ["scope"] });
        client.removeQueries({ queryKey: ["scope"] });
      } else {
        client.removeQueries({queryKey: ["scope"], type: "inactive",
          predicate: query => query.state.status !== "success" || query.state.isInvalidated});
      }
      client.getMutationCache().clear();
      store.setState({
        session,
        context: context && { ...context, request_epoch: epoch },
      });
    },
  };
}

export function permitted(
  session: SessionView,
  context: ViewContext,
  resource: string,
  action: string,
  purpose: string,
) {
  return (
    session.principal.principal_id === context.principal_id &&
    session.policy_version === context.policy_version &&
    sameSessionScope(context, session) &&
    session.capabilities.some(
      (capability) =>
        capability.environment_id === context.environment_id &&
        capability.organization_id === context.organization_id &&
        capability.resource_id === resource &&
        capability.action === action &&
        capability.purpose === purpose,
    )
  );
}

export const contextStore = createContextStore();

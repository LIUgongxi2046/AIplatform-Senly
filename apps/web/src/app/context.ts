import { createStore } from "zustand/vanilla";
import { QueryClient } from "@tanstack/react-query";
import type { SessionScope, SessionView } from "@senly/contracts/core";

export interface SessionScopeIdentity {
  scope_id: string | null;
  scope_version: string | null;
  membership_id: string | null;
  position_id: string | null;
  purpose: string | null;
}

export interface ViewContext extends Partial<SessionScopeIdentity> {
  scope_source?: "SESSION" | "RUN";
  principal_id: string;
  environment_id: string;
  organization_id: string;
  policy_version: string;
  screen_id: string;
  object_id: string | null;
  object_version: string | null;
  session_id: string | null;
  request_epoch: number;
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: false, refetchOnWindowFocus: false },
    mutations: { retry: false },
  },
});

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
  ] as const;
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
      ++epoch;
      for (const cleanup of cleanups) cleanup();
      void client.cancelQueries({ queryKey: ["scope"] });
      client.removeQueries({ queryKey: ["scope"] });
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

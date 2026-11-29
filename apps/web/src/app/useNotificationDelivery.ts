import { useEffect, useRef, useState } from "react";
import { useStore } from "zustand";
import { createStore } from "zustand/vanilla";
import type { SessionScope, SessionView } from "@senly/contracts/core";
import type {
  NotificationDeliveryAttemptView,
  NotificationDeliveryEvent,
  NotificationDeliveryReceipt,
} from "@senly/contracts/personal";
import type { ViewContext } from "./context";
import type { ApiClient } from "../lib/api";
import { checked, validator } from "../lib/schema";

const eventValidator = validator<NotificationDeliveryEvent>(
  "urn:senly:lld:personal:1.0.0",
  "NotificationDeliveryEvent",
);
const receiptValidator = validator<NotificationDeliveryReceipt>(
  "urn:senly:lld:personal:1.0.0",
  "NotificationDeliveryReceipt",
);
const attemptValidator = validator<NotificationDeliveryAttemptView>(
  "urn:senly:lld:personal:1.0.0",
  "NotificationDeliveryAttemptView",
);
const updates = createStore(() => ({ scope: "", revision: 0 }));

type NotificationScope = Pick<
  ViewContext,
  | "principal_id"
  | "environment_id"
  | "organization_id"
  | "policy_version"
  | "scope_id"
  | "scope_version"
>;

function scopeKey(scope: NotificationScope) {
  return JSON.stringify([
    scope.principal_id,
    scope.environment_id,
    scope.organization_id,
    scope.policy_version,
    scope.scope_id,
    scope.scope_version,
  ]);
}

export function useNotificationRevision(context: ViewContext) {
  const key = scopeKey(context);
  return useStore(updates, (state) =>
    state.scope === key ? state.revision : 0,
  );
}

function openDeliveryChannel(
  api: ApiClient,
  scope: SessionScope & Pick<NotificationScope, "principal_id">,
  onError: (error: unknown) => void,
) {
  const controller = new AbortController();
  const attempts = new Map<
    string,
    {
      event: NotificationDeliveryEvent;
      confirmed: boolean;
    }
  >();
  let source: EventSource;
  const key = scopeKey(scope);
  const changed = () =>
    updates.setState((state) => ({
      scope: key,
      revision: state.scope === key ? state.revision + 1 : 1,
    }));
  const fail = (error: unknown) => {
    if (controller.signal.aborted) return;
    source.close();
    onError(error);
  };
  const receive = async (message: MessageEvent<string>) => {
    controller.signal.throwIfAborted();
    const event = checked(eventValidator, JSON.parse(message.data));
    if (
      event.environment_id !== scope.environment_id ||
      event.organization_id !== scope.organization_id ||
      event.receiver_id !== scope.principal_id ||
      message.lastEventId !== event.attempt_id
    )
      throw new Error("通知送达事件与当前范围或原发送尝试不一致");
    const prior = attempts.get(event.attempt_id);
    if (prior) {
      if (
        prior.event.notification_id !== event.notification_id ||
        prior.event.displayed_revision !== event.displayed_revision ||
        prior.event.source_request_ref !== event.source_request_ref
      )
        throw new Error("原发送尝试关联的通知事件发生变化");
      return;
    }
    const original = { event, confirmed: false };
    attempts.set(event.attempt_id, original);
    changed();
    const receipt = await api.write(
      `/api/v1/notifications/${encodeURIComponent(event.notification_id)}/delivery-receipts`,
      {
        attempt_id: event.attempt_id,
        displayed_revision: event.displayed_revision,
        source_request_ref: event.source_request_ref,
      },
      `notification-delivery-${event.attempt_id}`,
      receiptValidator,
      controller.signal,
    );
    controller.signal.throwIfAborted();
    if (
      receipt.environment_id !== event.environment_id ||
      receipt.organization_id !== event.organization_id ||
      receipt.notification_id !== event.notification_id ||
      receipt.receiver_id !== event.receiver_id ||
      receipt.attempt_id !== event.attempt_id ||
      receipt.channel !== event.channel ||
      receipt.status !== "Delivered" ||
      receipt.finished_at === null
    )
      throw new Error("通知送达回执与原发送尝试不一致");
    original.confirmed = true;
    changed();
  };
  const connect = () => {
    if (controller.signal.aborted) {
      onError(new Error("当前通知范围已经结束，请重新选择有效范围"));
      return;
    }
    source?.close();
    const url = new URL("/api/v1/notifications/stream", window.location.origin);
    url.searchParams.set("scope_id", scope.scope_id);
    url.searchParams.set("scope_version", scope.scope_version);
    source = new EventSource(url, { withCredentials: true });
    source.addEventListener("open", () => {
      onError(null);
    });
    source.addEventListener("notification.delivery", (event) => {
      void receive(event as MessageEvent<string>).then(undefined, fail);
    });
    source.addEventListener("error", () => {
      fail(new Error("通知连接中断，请查询原送达结果或重新连接"));
    });
  };
  const readOriginal = async () => {
    for (const original of attempts.values()) {
      if (original.confirmed) continue;
      const event = original.event;
      const result = await api.read(
        `/api/v1/notifications/${encodeURIComponent(event.notification_id)}/delivery-attempts/${encodeURIComponent(event.attempt_id)}`,
        attemptValidator,
        controller.signal,
      );
      controller.signal.throwIfAborted();
      if (
        result.environment_id !== event.environment_id ||
        result.organization_id !== event.organization_id ||
        result.notification_id !== event.notification_id ||
        result.receiver_id !== event.receiver_id ||
        result.attempt_id !== event.attempt_id ||
        result.channel !== event.channel ||
        result.source_request_ref !== event.source_request_ref
      )
        throw new Error("原通知发送结果与当前范围不一致");
      if (result.status !== "Delivered")
        throw new Error(`原通知发送状态为 ${result.status}，送达确认仍需核查`);
      original.confirmed = true;
      changed();
    }
  };
  connect();
  const unsubscribe = api.subscribeAccessFailure(() => {
    controller.abort();
    source.close();
    onError(new Error("当前通知访问权限需要重新核验"));
  });
  return {
    reconnect: connect,
    readOriginal,
    close() {
      controller.abort();
      source.close();
      unsubscribe();
    },
  };
}

export function useNotificationDelivery(api: ApiClient, session?: SessionView) {
  const [error, setError] = useState<unknown>(null);
  const channel = useRef<ReturnType<typeof openDeliveryChannel> | null>(null);
  const scope = session?.current_scope;
  const allowed =
    session?.principal.kind === "EMPLOYEE" &&
    scope &&
    scope.policy_version === session.policy_version &&
    session.capabilities.some(
      (capability) =>
        capability.environment_id === scope.environment_id &&
        capability.organization_id === scope.organization_id &&
        capability.action === "notification.read",
    );
  const key = allowed
    ? JSON.stringify([
        session.principal.principal_id,
        scope,
        session.policy_version,
      ])
    : null;
  useEffect(() => {
    setError(null);
    if (!key || !session?.current_scope) return;
    const selected = session.current_scope;
    const remaining = new Date(selected.expires_at).getTime() - Date.now();
    if (remaining <= 0) return;
    const current = openDeliveryChannel(
      api,
      {
        ...selected,
        principal_id: session.principal.principal_id,
      },
      setError,
    );
    channel.current = current;
    const timer = setTimeout(
      () => {
        current.close();
        setError(new Error("当前通知范围已经到期，请重新选择有效范围"));
      },
      Math.min(remaining, 2147483647),
    );
    return () => {
      clearTimeout(timer);
      current.close();
      channel.current = null;
    };
  }, [api, key]);
  return {
    error,
    reconnect() {
      setError(null);
      channel.current?.reconnect();
    },
    readOriginal() {
      void channel.current?.readOriginal().then(
        () => setError(new Error("原送达结果已经核查，请重新连接通知")),
        (failure: unknown) => setError(failure),
      );
    },
  };
}

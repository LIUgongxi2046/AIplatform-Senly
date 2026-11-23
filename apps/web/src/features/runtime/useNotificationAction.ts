import { useEffect, useRef, useState } from "react";
import type {
  NotificationAcknowledgeInput,
  NotificationMessageView,
} from "@senly/contracts/personal";
import type { ViewContext } from "../../app/context";
import { ApiError } from "../../lib/api";
import type { ApiClient } from "../../lib/api";
import { validator } from "../../lib/schema";

const messageValidator = validator<NotificationMessageView>(
  "urn:senly:lld:personal:1.0.0",
  "NotificationMessageView",
);

export function notificationSourceHref(message: NotificationMessageView) {
  if (message.source_kind === "CASE") {
    return `#C11?${new URLSearchParams({ case: message.source_resource_id })}`;
  }
  if (message.source_run_id === null) throw new Error("通知缺少原Run编号");
  return `#R02?${new URLSearchParams({ run: message.source_run_id })}`;
}

export function useNotificationAction(api: ApiClient, context: ViewContext) {
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const busy = useRef(false);
  const abort = useRef(new AbortController());
  const original = useRef<{
    id: string;
    key: string;
    input: NotificationAcknowledgeInput;
  } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    abort.current = controller;
    original.current = null;
    busy.current = false;
    setPending(false);
    setError(null);
    return () => controller.abort();
  }, [
    context.request_epoch,
    context.principal_id,
    context.environment_id,
    context.organization_id,
  ]);

  const open = (message: NotificationMessageView) => {
    if (busy.current) return;
    if (message.read_state === "READ") {
      window.location.hash = notificationSourceHref(message);
      return;
    }
    if (original.current?.id !== message.resource_id) {
      original.current = {
        id: message.resource_id,
        key: crypto.randomUUID(),
        input: {
          version: message.version,
          source_ref: message.event_id,
          reason: "查看通知并打开关联对象",
          displayed_revision: message.revision,
        },
      };
    }
    const action = original.current;
    const signal = abort.current.signal;
    busy.current = true;
    setPending(true);
    setError(null);
    const execute = async () => {
      const saved = await api.writeVersioned(
        `/api/v1/notifications/${encodeURIComponent(message.resource_id)}/acknowledge`,
        action.input,
        action.key,
        action.input.version,
        messageValidator,
        signal,
      );
      signal.throwIfAborted();
      if (
        saved.resource_id !== message.resource_id ||
        saved.environment_id !== context.environment_id ||
        saved.organization_id !== context.organization_id ||
        saved.read_state !== "READ" ||
        saved.read_by !== context.principal_id ||
        saved.receiver_id !== context.principal_id ||
        saved.event_id !== message.event_id ||
        saved.source_kind !== message.source_kind ||
        saved.source_resource_id !== message.source_resource_id ||
        saved.source_version !== message.source_version ||
        saved.source_run_id !== message.source_run_id ||
        saved.revision !== message.revision ||
        BigInt(saved.version) <= BigInt(action.input.version)
      )
        throw new Error("通知阅读回执与当前主体或原消息不一致");
      return saved;
    };
    void execute().then(
      (saved) => {
        if (signal.aborted) return;
        original.current = null;
        busy.current = false;
        setPending(false);
        window.location.hash = notificationSourceHref(saved);
      },
      (failure: unknown) => {
        if (signal.aborted) return;
        busy.current = false;
        setPending(false);
        setError(failure);
      },
    );
  };
  const prepareReread = () => {
    if (error instanceof ApiError && [409, 412, 422].includes(error.status))
      original.current = null;
    setError(null);
  };
  return { open, error, pending, prepareReread };
}

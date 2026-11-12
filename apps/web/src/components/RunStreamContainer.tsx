import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { ViewContext } from "../app/context";
import { resourceKey, contextStore } from "../app/context";
import { ApiClient, ApiError } from "../lib/api";
import { RunStream, ContextChangedError } from "../lib/run-stream";
import type {
  ResourceReader,
  RunProjection,
  StreamState,
} from "../lib/run-stream";
import { ErrorPanel, FourStatePanel, StatusPanel } from "./States";
import { MessageList } from "./MessageList";
import { StreamRecovery } from "../lib/stream-recovery";

export function RunStreamContainer({
  api,
  context,
  run_id,
  read,
}: {
  api: ApiClient;
  context: ViewContext;
  run_id: string;
  read: ResourceReader;
}) {
  const [projection, setProjection] = useState<RunProjection | null>(null);
  const [state, setState] = useState<StreamState>("idle");
  const [error, setError] = useState<unknown>(null);
  const [cancelling, setCancelling] = useState(false);
  const stream = useRef<RunStream | null>(null);
  const recovery = useRef<StreamRecovery | null>(null);
  const cancellation = useRef<string | null>(null);
  const cancelPending = useRef(false);
  const client = useQueryClient();
  useEffect(() => {
    const current = new RunStream(
      api,
      context,
      run_id,
      read,
      (next, connection) => {
        setProjection(next);
        setState(connection);
        if (connection === "interrupted") manager.interrupted();
        if (next) {
          client.setQueryData(resourceKey(context, "run"), next.run);
          for (const value of next.resources.values())
            void client.invalidateQueries({
              queryKey: resourceKey(context, value.pointer.resource_type).slice(
                0,
                6,
              ),
            });
        }
      },
      setError,
    );
    const manager = new StreamRecovery(
      () =>
        current
          .recover()
          .then(undefined, (failure: unknown) =>
            current.rebuildExpired(failure),
          ),
      setError,
      (failure: unknown) => {
        if (failure instanceof ContextChangedError) {
          contextStore.replace(null, null);
          void client.resetQueries({ queryKey: ["session"] });
          return;
        }
        if (failure instanceof ApiError && [401, 403].includes(failure.status))
          current.fail(failure);
        else current.interrupt(failure);
      },
    );
    recovery.current = manager;
    stream.current = current;
    setError(null);
    const unregister = contextStore.registerCleanup(() => {
      manager.dispose();
      current.dispose();
    });
    void current
      .start()
      .then(undefined, (failure: unknown) => current.fail(failure));
    return () => {
      unregister();
      manager.dispose();
      current.dispose();
      stream.current = null;
      recovery.current = null;
    };
  }, [api, context, run_id, read, client]);
  const recover = async () => {
    setError(null);
    await recovery.current?.manual();
  };
  const cancel = async () => {
    if (!projection || cancelPending.current) return;
    cancelPending.current = true;
    setCancelling(true);
    cancellation.current ??= crypto.randomUUID();
    await stream.current
      ?.cancel("员工请求取消", cancellation.current)
      .then(undefined, setError);
    cancelPending.current = false;
    setCancelling(false);
  };
  return (
    <section aria-label="任务运行记录">
      <p role="status" aria-live="polite">
        连接状态 {state}
      </p>
      {(state === "connecting" || state === "reconnecting") && (
        <StatusPanel state="recovering" />
      )}
      {error !== null && <ErrorPanel error={error} />}
      {state === "interrupted" && (
        <button type="button" onClick={() => void recover()}>
          恢复原任务记录
        </button>
      )}
      {projection && (
        <>
          <FourStatePanel run={projection.run} />
          {projection.run.execution_state.startsWith("Waiting") && (
            <StatusPanel state="waiting" />
          )}
          {projection.run.execution_state === "Cancelled" && (
            <StatusPanel state="cancelled" />
          )}
          <MessageList
            messages={[...projection.resources.values()].filter(
              (value) => value.message,
            )}
          />
          {!projection.resources.size && <StatusPanel state="empty" />}
          <button
            type="button"
            disabled={
              cancelling ||
              [
                "Succeeded",
                "Failed",
                "Rejected",
                "Expired",
                "Cancelled",
              ].includes(projection.run.execution_state)
            }
            onClick={() => void cancel()}
          >
            取消任务执行
          </button>
        </>
      )}
    </section>
  );
}

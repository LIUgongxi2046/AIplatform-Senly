import { useEffect, useState } from "react";
import type { RunView } from "@senly/contracts";
import type { SessionView } from "@senly/contracts/core";
import { ApiClient } from "../../lib/api";

export function useRunContext(
  api: ApiClient,
  session: SessionView | undefined,
  run_id: string | null,
) {
  const identity =
    session && run_id
      ? JSON.stringify([
          session.principal.principal_id,
          session.policy_version,
          session.current_scope,
          run_id,
        ])
      : null;
  const [result, setResult] = useState<{
    identity: string | null;
    run: RunView | null;
    error: unknown;
  }>({ identity: null, run: null, error: null });
  useEffect(() => {
    if (!identity || !run_id) return;
    const controller = new AbortController();
    const read = async () => {
      const run = await api.run(run_id, controller.signal);
      controller.signal.throwIfAborted();
      if (run.run_id !== run_id) throw new Error("当前Run读取返回了其他任务");
      return run;
    };
    void read().then(
      (run) => {
        if (!controller.signal.aborted)
          setResult({ identity, run, error: null });
      },
      (error: unknown) => {
        if (!controller.signal.aborted)
          setResult({ identity, run: null, error });
      },
    );
    return () => controller.abort();
  }, [api, identity, run_id]);
  const current = result.identity === identity;
  return {
    run: identity && current ? result.run : null,
    error: identity && current ? result.error : null,
    pending: identity !== null && !current,
  };
}

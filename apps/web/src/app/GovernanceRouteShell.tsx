import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { ScreenProps } from "./SenlyApplication";
import { contextStore, resourceKey } from "./context";
import { ErrorPanel, StatusPanel } from "../components/States";
import { RunStream, type StreamState } from "../lib/run-stream";

const streamResources: Readonly<Record<string, {
  type: "action" | "audit";
  query: string;
}>> = {
  J10: { type: "audit", query: "harness-hook-audit" },
  N20: { type: "action", query: "ontology-proposals" },
  T17: { type: "audit", query: "plugin-installations" },
};

function GovernanceRunUpdates({ api, context, run_id, resource }: Pick<ScreenProps, "api" | "context"> & {
  run_id: string;
  resource: (typeof streamResources)[string];
}) {
  const client = useQueryClient();
  const [state, setState] = useState<StreamState>("idle");
  const [error, setError] = useState<unknown>(null);
  const currentStream = useRef<RunStream | null>(null);
  useEffect(() => {
    const versions = new Map<string, bigint>();
    const stream = new RunStream(api, context, run_id, null, (projection, connection) => {
      setState(connection);
      if (!projection) return;
      let changed = false;
      for (const { pointer } of projection.resources.values()) {
        if (pointer.resource_type !== resource.type) continue;
        const version = BigInt(pointer.version);
        if (version <= (versions.get(pointer.object_id) ?? 0n)) continue;
        versions.set(pointer.object_id, version);
        changed = true;
      }
      if (changed) {
        void client.invalidateQueries({ queryKey: resourceKey(context, resource.query).slice(0, 6) });
      }
    }, setError);
    currentStream.current = stream;
    const unregister = contextStore.registerCleanup(() => stream.dispose());
    void stream.start().then(undefined, (failure: unknown) => stream.fail(failure));
    return () => {
      unregister();
      currentStream.current = null;
      stream.dispose();
    };
  }, [api, context, run_id, resource, client]);

  if (error !== null) return <ErrorPanel error={error} />;
  if (state === "interrupted") return <button type="button" className="button" onClick={() => {
    const stream = currentStream.current;
    if (!stream) return;
    void stream.recover().then(undefined, (failure: unknown) => stream.rebuildExpired(failure))
      .then(undefined, (failure: unknown) => stream.fail(failure));
  }}>恢复原任务记录</button>;
  if (state === "connecting" || state === "reconnecting") return <StatusPanel state="recovering" />;
  return null;
}

export default function GovernanceRouteShell({ api, context, params }: ScreenProps) {
  const resource = streamResources[context.screen_id];
  const run_id = params.get("run");
  return <>
    {resource && run_id && <GovernanceRunUpdates key={`${context.request_epoch}:${run_id}`}
      api={api} context={context} run_id={run_id} resource={resource} />}
    <StatusPanel state="waiting" title="等待业务功能接入" />
  </>;
}

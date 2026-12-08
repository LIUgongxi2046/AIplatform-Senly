import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { arrayValidator, validator } from "../../lib/schema";

const schema = "urn:senly:lld:governance-upgrade:1.8.0";
export const base = "/api/v1/harness";

export function useHarnessList<T>(
  props: ScreenProps, path: string, definition: string, options?: { enabled?: boolean; key?: string },
) {
  return useQuery({
    queryKey: resourceKey(props.context, options?.key ?? `harness-${path}`, path),
    queryFn: ({ signal }) => props.api.read(`${base}/${path}`, arrayValidator<T>(schema, [definition]), signal),
    enabled: props.workbench !== "employee" && (options?.enabled ?? true),
  });
}

export function useHarnessPatch(props: ScreenProps) {
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), [props.context.request_epoch]);

  return <T,>(path: string, body: unknown, version: string, definition: string) => {
    active.current?.abort();
    const request = new AbortController();
    active.current = request;
    return props.api.patchVersioned(
      `${base}/${path}`, body, crypto.randomUUID(), version,
      validator<T>(schema, definition), request.signal,
    );
  };
}

export function useHarnessWrite(props: ScreenProps) {
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), [props.context.request_epoch]);

  return <T,>(path: string, body: unknown, definition: string, version?: string) => {
    active.current?.abort();
    const request = new AbortController();
    active.current = request;
    return props.api.write(
      `${base}/${path}`, body, crypto.randomUUID(), validator<T>(schema, definition),
      request.signal, version,
    );
  };
}

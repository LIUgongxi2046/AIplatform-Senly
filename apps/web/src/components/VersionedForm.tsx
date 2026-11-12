import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import type {
  DefaultValues,
  FieldValues,
  UseFormReturn,
} from "react-hook-form";
import type { ValidateFunction } from "ajv";
import type { ReactNode } from "react";
import { ApiError } from "../lib/api";
import { checked } from "../lib/schema";
import { Dialog } from "./Dialog";
import { ErrorPanel } from "./States";
import { markUnsaved } from "../app/unsaved";

export type FormState =
  | "pristine"
  | "dirty"
  | "validating"
  | "submitting"
  | "saved"
  | "conflict"
  | "error";
export interface VersionedValue<T> {
  version: string;
  value: T;
}

export function VersionedForm<T extends FieldValues>({
  initial,
  identity,
  schema,
  save,
  read,
  children,
  leave,
}: {
  initial: VersionedValue<T>;
  identity: string;
  schema: ValidateFunction<T>;
  save: (
    value: T,
    version: string,
    key: string,
    signal: AbortSignal,
  ) => Promise<void>;
  read: (signal: AbortSignal) => Promise<VersionedValue<T>>;
  children: (form: UseFormReturn<T>) => ReactNode;
  leave: () => void;
}) {
  const form = useForm<T>({ defaultValues: initial.value as DefaultValues<T> });
  const [state, setState] = useState<FormState>("pristine");
  const [version, setVersion] = useState(initial.version);
  const [current, setCurrent] = useState<VersionedValue<T> | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [leaving, setLeaving] = useState(false);
  const action = useRef<{ key: string; fingerprint: string } | null>(null);
  const busy = useRef(false);
  const abort = useRef(new AbortController());
  useEffect(() => {
    abort.current = new AbortController();
    const controller = abort.current;
    form.reset(initial.value);
    setVersion(initial.version);
    setState("pristine");
    setCurrent(null);
    setError(null);
    action.current = null;
    busy.current = false;
    return () => controller.abort();
  }, [identity]);
  useEffect(() => {
    markUnsaved(identity, form.formState.isDirty);
    return () => markUnsaved(identity, false);
  }, [identity, form.formState.isDirty]);
  useEffect(() => {
    const prevent = (event: BeforeUnloadEvent) => {
      if (form.formState.isDirty) event.preventDefault();
    };
    window.addEventListener("beforeunload", prevent);
    return () => window.removeEventListener("beforeunload", prevent);
  }, [form.formState.isDirty]);
  const submit = form.handleSubmit(async (value) => {
    if (
      busy.current ||
      state === "conflict" ||
      (error instanceof ApiError &&
        error.envelope.recovery_action === "RECONCILE_ORIGINAL")
    )
      return;
    busy.current = true;
    setState("validating");
    setError(null);
    const fingerprint = JSON.stringify({ value, version });
    if (action.current?.fingerprint !== fingerprint)
      action.current = { fingerprint, key: crypto.randomUUID() };
    const controller = abort.current;
    const signal = controller.signal;
    const execute = async () => {
      checked(schema, value);
      setState("submitting");
      await save(value, version, action.current!.key, signal);
      const saved = await read(signal);
      signal.throwIfAborted();
      checked(schema, saved.value);
      form.reset(saved.value);
      setVersion(saved.version);
      setState("saved");
      action.current = null;
    };
    await execute()
      .then(undefined, async (failure: unknown) => {
        if (signal.aborted) return;
        setError(failure);
        if (failure instanceof ApiError && failure.status === 409) {
          setState("conflict");
          await read(signal).then(
            (server) => {
              signal.throwIfAborted();
              checked(schema, server.value);
              setCurrent(server);
            },
            (readError: unknown) => {
              if (signal.aborted) return;
              setError(readError);
              setState("error");
            },
          );
        } else setState("error");
      })
      .then(undefined, (failure: unknown) => {
        if (signal.aborted) return;
        setError(failure);
        setState("error");
      })
      .finally(() => {
        if (abort.current === controller) busy.current = false;
      });
  });
  return (
    <form
      onSubmit={submit}
      onChange={() => {
        if (!busy.current && state !== "conflict") setState("dirty");
      }}
      aria-busy={state === "submitting" || state === "validating"}
    >
      {children(form)}
      <p role="status">表单状态 {state}</p>
      {error !== null && <ErrorPanel error={error} />}
      {state === "conflict" && current && (
        <section aria-label="处理版本冲突">
          <p>当前服务版本 {current.version}，本次编辑仍然保留</p>
          <button
            type="button"
            onClick={() => {
              setVersion(current.version);
              action.current = null;
              setState("dirty");
              setError(null);
            }}
          >
            保留编辑并采用当前版本
          </button>
          <button
            type="button"
            onClick={() => {
              form.reset(current.value);
              setVersion(current.version);
              setState("pristine");
              setError(null);
            }}
          >
            读取服务端内容
          </button>
        </section>
      )}
      <button
        type="submit"
        disabled={
          state === "submitting" ||
          state === "validating" ||
          state === "conflict" ||
          (error instanceof ApiError &&
            error.envelope.recovery_action === "RECONCILE_ORIGINAL")
        }
      >
        保存内容
      </button>
      <button
        type="button"
        onClick={() => {
          if (form.formState.isDirty) setLeaving(true);
          else leave();
        }}
      >
        离开页面
      </button>
      {leaving && (
        <Dialog title="处理未保存编辑" close={() => setLeaving(false)}>
          <button type="button" onClick={() => setLeaving(false)}>
            继续保留本次编辑
          </button>
          <button type="button" onClick={leave}>
            放弃编辑并离开
          </button>
        </Dialog>
      )}
    </form>
  );
}

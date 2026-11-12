import type { ErrorEnvelope, RunSnapshot, RunView } from "@senly/contracts";
import type {
  ControlledResult,
  SessionScopeSelectionInput,
  SessionView,
} from "@senly/contracts/core";
import type { ValidateFunction } from "ajv";
import { checked, coreValidator, sharedValidator } from "./schema";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly envelope: ErrorEnvelope,
  ) {
    super(envelope.message);
  }
}

export class ApiClient {
  private readonly accessListeners = new Set<() => void>();
  constructor(private readonly csrf: () => string | Promise<string>) {}

  subscribeAccessFailure(listener: () => void) {
    this.accessListeners.add(listener);
    return () => {
      this.accessListeners.delete(listener);
    };
  }

  async response(path: string, signal: AbortSignal, init: RequestInit = {}) {
    if (!path.startsWith("/api/v1/")) throw new Error("API路径未登记");
    const response = await fetch(path, {
      ...init,
      signal,
      credentials: "same-origin",
      cache: "no-store",
    });
    if (!response.ok) {
      const envelope = checked(
        sharedValidator<ErrorEnvelope>("ErrorEnvelope"),
        await response.json(),
      );
      if ([401, 403].includes(response.status))
        for (const listener of this.accessListeners) listener();
      throw new ApiError(response.status, envelope);
    }
    return response;
  }

  async read<T>(
    path: string,
    validate: ValidateFunction<T>,
    signal: AbortSignal,
  ) {
    return checked(validate, await (await this.response(path, signal)).json());
  }

  async write<T>(
    path: string,
    body: unknown,
    key: string,
    validate: ValidateFunction<T>,
    signal: AbortSignal,
  ) {
    const csrf = await this.csrf();
    if (!csrf) throw new Error("当前会话缺少CSRF凭证");
    return checked(
      validate,
      await (
        await this.response(path, signal, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrf,
            "Idempotency-Key": key,
          },
          body: JSON.stringify(body),
        })
      ).json(),
    );
  }

  session(signal: AbortSignal) {
    return this.read(
      "/api/v1/session",
      coreValidator<SessionView>("SessionView"),
      signal,
    );
  }
  selectScope(
    input: SessionScopeSelectionInput,
    key: string,
    signal: AbortSignal,
  ) {
    checked(
      coreValidator<SessionScopeSelectionInput>("SessionScopeSelectionInput"),
      input,
    );
    return this.write(
      "/api/v1/session/scope",
      input,
      key,
      coreValidator<SessionView>("SessionView"),
      signal,
    );
  }
  snapshot(run_id: string, signal: AbortSignal) {
    return this.read(
      `/api/v1/runs/${encodeURIComponent(run_id)}/snapshot`,
      sharedValidator<RunSnapshot>("RunSnapshot"),
      signal,
    );
  }
  run(run_id: string, signal: AbortSignal) {
    return this.read(
      `/api/v1/runs/${encodeURIComponent(run_id)}`,
      sharedValidator<RunView>("RunView"),
      signal,
    );
  }
  result(ref: string, signal: AbortSignal) {
    return this.read(
      `/api/v1/results/${encodeURIComponent(ref)}`,
      coreValidator<ControlledResult>("ControlledResult"),
      signal,
    );
  }
  async cursor(run_id: string, cursor: string, signal: AbortSignal) {
    const query = new URLSearchParams({ cursor });
    const response = await this.response(
      `/api/v1/runs/${encodeURIComponent(run_id)}/events/cursor?${query}`,
      signal,
    );
    if (response.status !== 204) throw new Error("游标复验未返回204");
  }
  async cancel(
    run_id: string,
    version: string,
    reason: string,
    key: string,
    signal: AbortSignal,
  ): Promise<RunView> {
    const validate = sharedValidator<RunView>("RunView");
    const csrf = await this.csrf();
    if (!csrf) throw new Error("当前会话缺少CSRF凭证");
    const response = await this.response(
      `/api/v1/runs/${encodeURIComponent(run_id)}/cancel`,
      signal,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf,
          "Idempotency-Key": key,
        },
        body: JSON.stringify({ reason, expected_version: version }),
      },
    );
    const value: unknown = await response.json();
    if (
      !value ||
      typeof value !== "object" ||
      !("run" in value) ||
      !("changed" in value) ||
      typeof value.changed !== "boolean"
    )
      throw new Error("取消回执格式无效");
    return checked(validate, value.run);
  }

  async logout(signal: AbortSignal) {
    const csrf = await this.csrf();
    if (!csrf) throw new Error("当前会话缺少CSRF凭证");
    const response = await this.response("/api/v1/auth/logout", signal, {
      method: "POST",
      headers: { "X-CSRF-Token": csrf },
    });
    if (response.status !== 204) throw new Error("退出会话未返回204");
  }
}

import type {
  ContinueRunInput,
  ErrorEnvelope,
  RunSnapshot,
  RunView,
} from "@senly/contracts";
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
  private readonly accessListeners = new Set<(error: ApiError) => void>();
  constructor(private readonly csrf: () => string | Promise<string>) {}

  subscribeAccessFailure(listener: (error: ApiError) => void) {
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
      const error = new ApiError(response.status, envelope);
      const stepOutputDenied =
        response.status === 403 &&
        envelope.code === "STEP_OUTPUT_ACCESS_DENIED" &&
        /^\/api\/v1\/runs\/[^/]+\/steps\/[^/]+\/output\?/.test(path);
      if ([401, 403].includes(response.status) && !stepOutputDenied)
        for (const listener of this.accessListeners) listener(error);
      throw error;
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
    current_version?: string,
  ) {
    return this.sendWrite(
      "POST",
      path,
      body,
      key,
      validate,
      signal,
      current_version,
    );
  }

  private async sendWrite<T>(
    method: "POST" | "PATCH" | "PUT",
    path: string,
    body: unknown,
    key: string,
    validate: ValidateFunction<T>,
    signal: AbortSignal,
    current_version?: string,
  ) {
    if (current_version !== undefined && !/^[1-9][0-9]*$/.test(current_version))
      throw new Error("当前资源版本必须使用正整数形式的字符串");
    const csrf = await this.csrf();
    if (!csrf) throw new Error("当前会话缺少CSRF凭证");
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrf,
      "Idempotency-Key": key,
    };
    if (current_version !== undefined)
      headers["If-Match"] = `"${current_version}"`;
    return checked(
      validate,
      await (
        await this.response(path, signal, {
          method,
          headers,
          body: JSON.stringify(body),
        })
      ).json(),
    );
  }

  writeVersioned<T>(
    path: string,
    body: unknown,
    key: string,
    current_version: string,
    validate: ValidateFunction<T>,
    signal: AbortSignal,
  ) {
    return this.write(path, body, key, validate, signal, current_version);
  }

  patchVersioned<T>(
    path: string,
    body: unknown,
    key: string,
    current_version: string,
    validate: ValidateFunction<T>,
    signal: AbortSignal,
  ) {
    return this.sendWrite(
      "PATCH",
      path,
      body,
      key,
      validate,
      signal,
      current_version,
    );
  }

  async putBinary(
    path: string,
    body: Uint8Array | ArrayBuffer | Blob,
    contentType: string,
    signal: AbortSignal,
  ): Promise<void> {
    const csrf = await this.csrf();
    if (!csrf) throw new Error("当前会话缺少CSRF凭证");
    const payload =
      body instanceof Uint8Array
        ? new Blob([new Uint8Array(body)], { type: contentType })
        : body;
    await this.response(path, signal, {
      method: "PUT",
      headers: {
        "Content-Type": contentType,
        "X-CSRF-Token": csrf,
      },
      body: payload,
    });
  }

  putVersioned<T>(
    path: string,
    body: unknown,
    key: string,
    current_version: string,
    validate: ValidateFunction<T>,
    signal: AbortSignal,
  ) {
    return this.sendWrite(
      "PUT",
      path,
      body,
      key,
      validate,
      signal,
      current_version,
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
  async readContinuation(run_id: string, signal: AbortSignal) {
    const response = await this.response(
      `/api/v1/runs/${encodeURIComponent(run_id)}/continuations`,
      signal,
    );
    const value: unknown = await response.json();
    return value === null
      ? null
      : checked(sharedValidator<RunView>("RunView"), value);
  }

  continueRun(
    run_id: string,
    input: ContinueRunInput,
    key: string,
    signal: AbortSignal,
  ) {
    checked(sharedValidator<ContinueRunInput>("ContinueRunInput"), input);
    return this.write(
      `/api/v1/runs/${encodeURIComponent(run_id)}/continuations`,
      input,
      key,
      sharedValidator<RunView>("RunView"),
      signal,
    );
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

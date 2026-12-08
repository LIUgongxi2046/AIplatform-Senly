import type {
  MessageResult,
  ResourcePointer,
  RunSnapshot,
  RunView,
  StreamEvent,
} from "@senly/contracts";
import type { SessionView } from "@senly/contracts/core";
import type { StepResult } from "@senly/contracts/runtime";
import type { ViewContext } from "../app/context";
import { sameSessionScope } from "../app/context";
import { ApiClient, ApiError } from "./api";
import { checked, sharedValidator, runtimeValidator } from "./schema";

export type StreamState =
  | "idle"
  | "connecting"
  | "streaming"
  | "reconnecting"
  | "completed"
  | "interrupted"
  | "error";
export interface MessageProjection {
  result: MessageResult;
  text: string;
}
export interface ResourceValue {
  pointer: ResourcePointer;
  content: unknown;
  message?: MessageProjection;
}
export interface RunProjection {
  run: RunView;
  resources: Map<string, ResourceValue>;
  sequence: string;
  cursor: string;
  aggregate_version: string;
}
export type ResourceReader = (
  pointer: ResourcePointer,
  signal: AbortSignal,
) => Promise<ResourceValue>;
export class ContextChangedError extends Error {}

function verifyRun(run: RunView, context: ViewContext, run_id: string) {
  if (
    run.run_id !== run_id ||
    run.environment_id !== context.environment_id ||
    run.organization_id !== context.organization_id
  )
    throw new Error("Run范围不匹配");
}

export async function rebuildSnapshot(
  snapshot: RunSnapshot,
  context: ViewContext,
  run_id: string,
  read: ResourceReader | null,
  signal: AbortSignal,
): Promise<RunProjection> {
  checked(sharedValidator<RunSnapshot>("RunSnapshot"), snapshot);
  verifyRun(snapshot.run, context, run_id);
  const resources = new Map<string, ResourceValue>();
  for (const pointer of snapshot.resources) {
    const key = `${pointer.resource_type}:${pointer.object_id}`;
    if (resources.has(key)) throw new Error("快照资源重复");
    const value = read ? await read(pointer, signal) : { pointer, content: null };
    if (read) verifyResource(pointer, value);
    resources.set(key, value);
  }
  signal.throwIfAborted();
  return {
    run: snapshot.run,
    resources,
    sequence: snapshot.run.snapshot_sequence,
    cursor: snapshot.run.cursor,
    aggregate_version: snapshot.run.version,
  };
}

function verifyResource(pointer: ResourcePointer, value: ResourceValue) {
  if (
    pointer.object_id !== value.pointer.object_id ||
    pointer.resource_type !== value.pointer.resource_type ||
    pointer.version !== value.pointer.version ||
    pointer.result_ref !== value.pointer.result_ref
  )
    throw new Error("结果与资源版本不匹配");
  if (pointer.resource_type === "message") {
    if (!value.message) throw new Error("消息缺少累计正文");
    checked(
      sharedValidator<MessageResult>("MessageResult"),
      value.message.result,
    );
    if (value.message.result.message_id !== pointer.object_id)
      throw new Error("消息对象不匹配");
  }
}

export class RunStream {
  projection: RunProjection | null = null;
  state: StreamState = "idle";
  private source: EventSource | null = null;
  private abort = new AbortController();
  private generation = 0;
  private seen = new Set<string>();
  private pending = 0;
  private queue: Promise<void> = Promise.resolve();
  private disposed = false;
  private frame: number | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private readonly api: ApiClient,
    private readonly context: ViewContext,
    private readonly run_id: string,
    private readonly read: ResourceReader | null,
    private readonly publish: (
      projection: RunProjection | null,
      state: StreamState,
    ) => void,
    private readonly report: (error: unknown) => void,
  ) {}

  private notify(immediate = false) {
    if (immediate) {
      if (this.frame !== null) cancelAnimationFrame(this.frame);
      if (this.timer !== null) clearTimeout(this.timer);
      this.frame = null;
      this.timer = null;
      this.publish(this.projection, this.state);
      return;
    }
    if (this.frame !== null) return;
    const flush = () => this.notify(true);
    this.frame = requestAnimationFrame(flush);
    this.timer = setTimeout(flush, 50);
  }

  async start() {
    this.disposed = false;
    this.state = "connecting";
    this.notify(true);
    await this.rebuild();
    this.connect();
  }

  private async rebuild() {
    const generation = ++this.generation;
    this.source?.close();
    this.abort.abort();
    this.abort = new AbortController();
    this.pending = 0;
    const signal = this.abort.signal;
    this.state = "reconnecting";
    this.notify(true);
    const snapshot = await this.api.snapshot(this.run_id, signal);
    const projection = await rebuildSnapshot(
      snapshot,
      this.context,
      this.run_id,
      this.read,
      signal,
    );
    if (generation !== this.generation) return;
    this.projection = projection;
    this.seen.clear();
    this.notify(true);
  }

  private connect() {
    if (!this.projection) throw new Error("流缺少初始快照");
    const terminal = [
      "Succeeded",
      "Failed",
      "Rejected",
      "Expired",
      "Cancelled",
    ].includes(this.projection.run.execution_state);
    if (terminal) {
      this.state = "completed";
      this.notify(true);
      return;
    }
    const query = new URLSearchParams({ cursor: this.projection.cursor });
    const source = new EventSource(
      `/api/v1/runs/${encodeURIComponent(this.run_id)}/events?${query}`,
    );
    this.source = source;
    const generation = this.generation;
    source.onopen = () => {
      if (generation === this.generation) {
        this.state = "streaming";
        this.notify(true);
      }
    };
    source.onerror = () => {
      source.close();
      if (generation !== this.generation) return;
      this.state = "interrupted";
      this.notify(true);
    };
    const receive = (message: MessageEvent<string>) => {
      if (generation !== this.generation) return;
      if (++this.pending > 256) {
        source.close();
        const rebuilding = this.rebuild();
        const rebuildingGeneration = this.generation;
        this.queue = rebuilding.then(
          () => {
            if (rebuildingGeneration === this.generation) this.connect();
          },
          (error: unknown) => {
            if (rebuildingGeneration === this.generation) this.fail(error);
          },
        );
        return;
      }
      let workGeneration = generation;
      this.queue = this.queue
        .then(async () => {
          if (generation !== this.generation) return;
          --this.pending;
          const event = checked(
            sharedValidator<StreamEvent>("StreamEvent"),
            JSON.parse(message.data),
          );
          const outcome = await this.apply(event);
          if (outcome === "gap") {
            workGeneration = this.generation + 1;
            await this.rebuild();
            if (workGeneration === this.generation) this.connect();
          }
        })
        .then(undefined, (error: unknown) => {
          if (workGeneration === this.generation) this.fail(error);
        });
    };
    source.onmessage = receive;
    for (const name of [
      "run.snapshot",
      "run.state_changed",
      "step.started",
      "step.waiting",
      "step.updated",
      "message.delta",
      "message.updated",
      "message.completed",
      "reference.available",
      "action.updated",
      "usage.updated",
      "audit.updated",
      "run.finished",
    ])
      source.addEventListener(name, receive as EventListener);
  }

  async apply(event: StreamEvent): Promise<"applied" | "duplicate" | "gap"> {
    checked(sharedValidator<StreamEvent>("StreamEvent"), event);
    if (!this.projection) throw new Error("流缺少快照");
    if (
      event.run_id !== this.run_id ||
      event.environment_id !== this.context.environment_id ||
      event.organization_id !== this.context.organization_id
    )
      throw new Error("事件范围不匹配");
    if (
      this.seen.has(event.event_id) ||
      BigInt(event.sequence) <= BigInt(this.projection.sequence)
    )
      return "duplicate";
    if (BigInt(event.sequence) !== BigInt(this.projection.sequence) + 1n)
      return "gap";
    const generation = this.generation;
    const data = event.data;
    const next = {
      ...this.projection,
      resources: new Map(this.projection.resources),
    };
    if (BigInt(event.aggregate_version) < BigInt(next.aggregate_version))
      throw new Error("Run版本次序无效");
    if (data.kind === "delta" && this.read) {
      const key = `message:${data.message_id}`;
      const resource = next.resources.get(key);
      if (
        !resource?.message ||
        resource.message.result.status !== "Streaming" ||
        resource.message.result.next_part_index !== data.part_index
      )
        throw new Error("消息增量下标无效");
      next.resources.set(key, {
        ...resource,
        message: {
          result: {
            ...resource.message.result,
            next_part_index: data.part_index + 1,
          },
          text: resource.message.text + data.delta,
        },
      });
    }
    if (data.kind === "snapshot") {
      verifyRun(data.run, this.context, this.run_id);
      if (
        data.run.snapshot_sequence !== event.sequence ||
        data.run.cursor !== event.cursor ||
        data.run.version !== event.aggregate_version
      )
        throw new Error("Run水位不匹配");
      next.run = data.run;
    }
    if (data.kind === "resource_changed") {
      const key = `${data.resource_type}:${data.object_id}`;
      const previous = next.resources.get(key);
      if (previous && BigInt(data.version) <= BigInt(previous.pointer.version))
        throw new Error("资源版本次序无效");
      const pointer: ResourcePointer = {
        object_id: data.object_id,
        resource_type: data.resource_type,
        version: data.version,
        result_ref: data.result_ref,
      };
      const value = this.read
        ? await this.read(pointer, this.abort.signal)
        : { pointer, content: null };
      if (this.read) verifyResource(pointer, value);
      if (
        this.read &&
        event.event_type === "message.completed" &&
        value.message?.result.status !== "Completed"
      )
        throw new Error("消息完成事件缺少完成状态");
      if (this.read && data.resource_type === "step") {
        const step = checked(
          runtimeValidator<StepResult>("StepResult"),
          value.content,
        );
        if (
          (event.event_type === "step.started" && step.status !== "Running") ||
          (event.event_type === "step.waiting" && step.status !== "Waiting")
        )
          throw new Error("步骤结果与开始或等待事件状态不一致");
      }
      if (
        previous?.message &&
        value.message &&
        value.message.result.next_part_index <
          previous.message.result.next_part_index
      )
        throw new Error("消息累计位置次序无效");
      if (generation !== this.generation) return "duplicate";
      next.resources.set(key, value);
    }
    next.sequence = event.sequence;
    next.cursor = event.cursor;
    next.aggregate_version = event.aggregate_version;
    if (
      event.event_type === "run.finished" &&
      !["Succeeded", "Failed", "Rejected", "Expired", "Cancelled"].includes(
        next.run.execution_state,
      )
    )
      throw new Error("Run完成事件缺少有效终态");
    this.projection = next;
    this.seen.add(event.event_id);
    if (this.seen.size > 512)
      this.seen.delete(this.seen.values().next().value!);
    if (event.event_type === "run.finished") {
      this.source?.close();
      this.state = "completed";
    }
    this.notify(data.kind !== "delta");
    return "applied";
  }

  async recover() {
    const generation = this.generation;
    const signal = this.abort.signal;
    this.state = "reconnecting";
    this.notify(true);
    const session: SessionView = await this.api.session(signal);
    signal.throwIfAborted();
    if (generation !== this.generation) return;
    if (
      session.principal.principal_id !== this.context.principal_id ||
      session.policy_version !== this.context.policy_version ||
      !sameSessionScope(this.context, session) ||
      !session.memberships.some(
        (membership) =>
          membership.organization_id === this.context.organization_id,
      )
    ) {
      this.dispose();
      throw new ContextChangedError("当前身份或权限已经变化");
    }
    if (!this.projection) throw new Error("恢复缺少原游标");
    // 410由HTTP层报告，容器调用rebuildExpired完成当前快照重建。
    await this.api.cursor(this.run_id, this.projection.cursor, signal);
    signal.throwIfAborted();
    if (generation !== this.generation) return;
    this.source?.close();
    this.connect();
  }

  async cancel(reason: string, key: string) {
    if (!this.projection) throw new Error("取消缺少Run版本");
    const signal = this.abort.signal;
    const current = await this.api.run(this.run_id, signal);
    signal.throwIfAborted();
    verifyRun(current, this.context, this.run_id);
    if (
      BigInt(current.version) < BigInt(this.projection.run.version) ||
      BigInt(current.snapshot_sequence) < BigInt(this.projection.sequence)
    )
      throw new Error("取消前读取的Run版本或水位无效");
    const run = await this.api.cancel(
      this.run_id,
      current.version,
      reason,
      key,
      signal,
    );
    signal.throwIfAborted();
    verifyRun(run, this.context, this.run_id);
    await this.rebuild();
    this.connect();
  }

  async rebuildExpired(error: unknown) {
    if (!(error instanceof ApiError) || error.status !== 410) throw error;
    await this.rebuild();
    this.connect();
  }

  fail(error: unknown) {
    if (this.disposed) return;
    this.source?.close();
    ++this.generation;
    this.abort.abort();
    if (error instanceof ApiError && [401, 403].includes(error.status))
      this.projection = null;
    this.state = "error";
    this.notify(true);
    this.report(error);
  }

  interrupt(error: unknown) {
    if (this.disposed) return;
    this.source?.close();
    this.state = "interrupted";
    this.notify(true);
    this.report(error);
  }

  dispose() {
    this.disposed = true;
    ++this.generation;
    this.source?.close();
    this.abort.abort();
    if (this.frame !== null) cancelAnimationFrame(this.frame);
    if (this.timer !== null) clearTimeout(this.timer);
    this.projection = null;
    this.state = "idle";
    this.publish(null, this.state);
  }
}

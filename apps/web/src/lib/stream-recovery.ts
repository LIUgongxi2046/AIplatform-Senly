import { ApiError } from "./api";
import { ContextChangedError } from "./run-stream";

export class StreamRecovery {
  private timer: ReturnType<typeof setTimeout> | null = null;
  private attempt = 0;
  private working = false;
  private disposed = false;

  constructor(
    private readonly restore: () => Promise<void>,
    private readonly report: (error: unknown) => void,
    private readonly exhausted: (error: unknown) => void,
    private readonly delays: readonly number[] = [1000, 3000, 10000],
  ) {
    if (
      delays.length !== 3 ||
      delays.some((delay) => !Number.isFinite(delay) || delay <= 0)
    )
      throw new Error("事件恢复需要三项有效间隔");
  }

  interrupted() {
    if (this.disposed || this.working || this.timer !== null) return;
    if (this.attempt >= this.delays.length) {
      this.report(new Error("连接恢复次数已经用尽，请手动恢复原记录"));
      return;
    }
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.restoreOnce();
    }, this.delays[this.attempt]);
  }

  private async restoreOnce() {
    if (this.disposed) return;
    this.working = true;
    ++this.attempt;
    await this.restore().then(
      () => {
        this.working = false;
      },
      (error: unknown) => {
        this.working = false;
        if (this.disposed) return;
        this.report(error);
        if (
          error instanceof ContextChangedError ||
          (error instanceof ApiError && [401, 403].includes(error.status))
        ) {
          this.dispose();
          this.exhausted(error);
          return;
        }
        if (this.attempt >= this.delays.length) {
          this.exhausted(error);
          return;
        }
        this.interrupted();
      },
    );
  }

  async manual() {
    if (this.working || this.disposed) return;
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
    this.attempt = 0;
    await this.restoreOnce();
  }

  dispose() {
    this.disposed = true;
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }
}

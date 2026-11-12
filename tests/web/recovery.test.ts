import assert from "node:assert/strict";
import test from "node:test";
import { StreamRecovery } from "../../apps/web/src/lib/stream-recovery.ts";
import { ApiError } from "../../apps/web/src/lib/api.ts";
import { setTimeout } from "node:timers/promises";

test("AC-C05 Given SIMULATED恢复配置 When 连续读取失败 Then 单一计时器执行三次并终止", async (t) => {
  let reads = 0;
  let exhausted = 0;
  const manager = new StreamRecovery(
    async () => {
      reads++;
      throw new Error("SIMULATED读取服务不可用");
    },
    () => {},
    () => {
      exhausted++;
    },
    [10, 20, 30],
  );
  t.after(() => manager.dispose());
  manager.interrupted();
  manager.interrupted();
  await t.waitFor(() => assert.equal(exhausted, 1), {
    timeout: 1000,
    interval: 5,
  });
  assert.equal(reads, 3);
});

test("AC-C05 Given SIMULATED撤权 When 恢复读取403 Then 终止全部恢复", async (t) => {
  let reads = 0;
  let exhausted = 0;
  const manager = new StreamRecovery(
    async () => {
      reads++;
      throw new ApiError(403, {
        code: "REVOKED",
        request_id: "00000000-0000-4000-8000-000000000001",
        message: "SIMULATED撤权",
        recovery_action: "REQUEST_ACCESS",
        retryable: false,
        related_refs: [],
      });
    },
    () => {},
    () => {
      exhausted++;
    },
    [10, 20, 30],
  );
  t.after(() => manager.dispose());
  manager.interrupted();
  await t.waitFor(() => assert.equal(exhausted, 1), {
    timeout: 1000,
    interval: 5,
  });
  assert.equal(reads, 1);
});

test("AC-C05 Given SIMULATED恢复计时 When 卸载容器 Then 清理计时器", async () => {
  let reads = 0;
  const manager = new StreamRecovery(
    async () => {
      reads++;
    },
    () => {},
    () => {},
    [10, 20, 30],
  );
  manager.interrupted();
  manager.dispose();
  await setTimeout(60);
  assert.equal(reads, 0);
});

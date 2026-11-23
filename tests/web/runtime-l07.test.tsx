import assert from "node:assert/strict";
import test from "node:test";
import ConnectionPage from "../../apps/web/src/features/runtime/ConnectionPage";
import {
  environment_id,
  organization_id,
  result_ref,
  run_id,
  runView,
  snapshot,
  step_id,
} from "./runtime-fixtures";
import { setupRuntimePage } from "./runtime-page-harness";

test("FR12 L07 使用原快照与 cursor 恢复连接", async (t) => {
  const page = await setupRuntimePage(t, [
    { path: `/api/v1/runs/${run_id}/snapshot`, response: snapshot(runView()) },
    {
      path: `/api/v1/results/${result_ref}`,
      response: {
        result_ref,
        schema_id: "urn:senly:lld:runtime:1.0.0#/$defs/StepResult",
        schema_version: "1.0.0",
        content: {
          schema_version: "1.0.0",
          environment_id,
          organization_id,
          run_id,
          step_id,
          node_key: "compute",
          activation_no: 0,
          status: "Succeeded",
          version: "2",
          result_ref: null,
          blockers: [],
          started_at: "2026-11-17T02:00:01Z",
          finished_at: "2026-11-17T02:00:02Z",
          error: null,
        },
      },
    },
  ]);
  page.renderPage(ConnectionPage, {
    screen_id: "L07",
    params: { run: run_id },
  });
  await page.screen.findAllByText(/连接状态/, {}, { timeout: 5000 });
  await page.waitFor(
    () => assert.equal(page.eventSources.length, 1),
    { timeout: 30000 },
  );
  assert.match(page.eventSources[0] ?? "", /cursor=SIMULATED-cursor/);
  assert.ok(
    page.requests.some(
      (request) => request.path === `/api/v1/runs/${run_id}/snapshot`,
    ),
  );
  assert.ok(
    page.requests.some(
      (request) => request.path === `/api/v1/results/${result_ref}`,
    ),
  );
});

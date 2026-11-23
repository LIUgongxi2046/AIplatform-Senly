import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { setTimeout } from "node:timers/promises";
import { promisify } from "node:util";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

const queryPostgres = promisify(execFile);

async function readActionIntent(run) {
  const { run_id, environment_id, organization_id } = run;
  for (const id of [run_id, environment_id, organization_id]) {
    assert.match(id, /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/);
  }
  const db = process.env;
  const statement = `
    SET senly.environment_id = '${environment_id}';
    SET senly.organization_id = '${organization_id}';
    SELECT row_to_json(action) FROM (
      SELECT intent.*, receipt.source_event_id, receipt.source_version, receipt.payload_ref
      FROM integration.action_intent intent
      LEFT JOIN integration.action_receipt receipt USING(environment_id,organization_id,action_id)
      WHERE intent.run_id='${run_id}'
    ) action;
  `;
  const { stdout } = await queryPostgres("psql", [
    "-XqAt",
    "--host",
    db.SENLY_C05_PROOF_DB_SOCKET,
    "--port",
    db.SENLY_C05_PROOF_DB_PORT,
    "--dbname",
    db.SENLY_C05_PROOF_DB_NAME,
    "--username",
    "senly_fr06_fulfillment",
    "--set",
    "ON_ERROR_STOP=1",
    "--command",
    statement,
  ]);
  const rows = stdout.trim().split("\n").filter(Boolean);
  assert.equal(rows.length, 1);
  return JSON.parse(rows[0]);
}

test("FR05 建单收到确定回执后完成原步骤且重提只回读", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin, backend_origin: backend } = configuration;
  const fixture = JSON.parse(await readFile(configuration.session_path, "utf8"));
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    baseURL: origin,
    ignoreHTTPSErrors: true,
  });
  await context.addCookies(fixture.cookies);
  const api = context.request;

  async function control(operation, input = {}) {
    const response = await api.post(`${backend}/__simulation/control`, {
      headers: { "X-Simulation-Control": fixture.control_secret },
      data: { operation, ...input },
    });
    assert.equal(response.status(), 200, operation);
    return response.json();
  }

  async function read(path) {
    const response = await api.get(path);
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  }

  const { run_id } = await control("new_fulfillment_run");
  const path = `/api/v1/runs/${run_id}`;
  const countsBefore = await control("fulfillment_source_state", {
    text: "normal",
  });
  const preflight = await read(
    "/api/v1/fulfillment/submissions?case_number=INV-0248",
  );
  const csrf = fixture.cookies.find((cookie) => cookie.name === "senly_csrf");
  assert.ok(csrf);
  const key = randomUUID();
  const data = {
    case_number: preflight.case_number,
    approval_id: preflight.approval_id,
    approval_parameter_digest: preflight.approval_parameter_digest,
    reason: "核对当前库存与原审批参数后提交",
    verified: true,
    run_ref: run_id,
  };
  async function submit(idempotencyKey = key) {
    const response = await api.post("/api/v1/fulfillment/submissions", {
      headers: {
        Origin: origin,
        "X-CSRF-Token": csrf.value,
        "Idempotency-Key": idempotencyKey,
      },
      data,
    });
    assert.equal(response.status(), 201, await response.text());
    return response.json();
  }

  const initial = await read(path);
  assert.equal(initial.execution_state, "Running");
  await control("fulfillment_source_state", { text: "pause" });
  const inFlight = submit();
  let dispatching;
  try {
    const deadline = Date.now() + 15000;
    while ((await control("fulfillment_source_state")).submissions === countsBefore.submissions) {
      assert.ok(Date.now() < deadline, "原建单请求应到达来源系统");
      await setTimeout(100);
    }
    dispatching = await readActionIntent(initial);
    assert.equal(dispatching.status, "Dispatching");
    assert.equal(dispatching.approval_ref, preflight.approval_id);
    assert.equal(dispatching.version, 1);
    assert.equal(dispatching.payload_ref, null);
  } finally {
    await control("fulfillment_source_state", { text: "resume" });
  }
  const accepted = await inFlight;
  assert.equal(accepted.state, "Accepted");
  assert.ok(accepted.document?.document_number);
  assert.equal(accepted.latest_receipt?.integrity_state, "Complete");

  const run = await read(path);
  assert.equal(
    run.execution_state,
    "Succeeded",
    "确认回执应完成原建单步骤及 Run",
  );
  assert.deepEqual(run.business_state, initial.business_state);
  assert.deepEqual((await read(`${path}/waits`)).items, []);
  const [step] = (await read(`${path}/steps`)).items;
  assert.equal(step.node_key, "submit-business-document");
  assert.equal(step.status, "Succeeded");
  const result = await read(`/api/v1/results/${step.result_ref}`);
  assert.equal(result.content.action_id, accepted.request_id);
  assert.equal(result.content.status, "Verified");
  assert.deepEqual(result.content.receipt_refs, [accepted.document.source_event_id]);
  const verified = await readActionIntent(initial);
  assert.deepEqual(verified, {
    ...dispatching,
    status: "Verified",
    version: 2,
    source_event_id: accepted.document.source_event_id,
    source_version: accepted.document.source_version,
    payload_ref: accepted.latest_receipt.evidence_id,
  });
  assert.equal(verified.action_id, accepted.request_id);
  assert.equal(verified.step_id, step.step_id);
  assert.equal(verified.business_key, accepted.idempotency_key);
  assert.equal(verified.parameter_hash, accepted.parameter_digest);
  const { admission } = await read(`${path}/technical`);
  assert.equal(verified.definition_version, admission.nodes[0].action.definition_version);
  assert.equal(verified.source_system_id, admission.nodes[0].action.source_system_id);

  const actionPath = `/api/v1/actions/${accepted.request_id}`;
  assert.equal((await api.get(actionPath)).status(), 403);
  await control("grant_action_read", { text: accepted.request_id });
  assert.deepEqual(await read(actionPath), {
    action_id: accepted.request_id,
    version: "2",
    status: "Verified",
    source_state: result.content.source_state,
    source_version: accepted.document.source_version,
    receipt_refs: [accepted.document.source_event_id],
    reconciliation_job_id: null,
  });
  assert.equal((await read(actionPath)).version, "2");
  await control("revoke_action_read", { text: accepted.request_id });
  assert.equal((await api.get(actionPath)).status(), 403);

  const [replayed, duplicate] = await Promise.all([submit(), submit(randomUUID())]);
  assert.equal(replayed.request_id, accepted.request_id);
  assert.equal(duplicate.request_id, accepted.request_id);
  assert.equal(duplicate.duplicate, true);
  assert.equal((await read(path)).version, run.version);
  assert.equal((await read(`${path}/steps`)).items[0].result_ref, step.result_ref);
  assert.deepEqual(await readActionIntent(initial), verified);
  const countsAfter = await control("fulfillment_source_state");
  assert.equal(countsAfter.submissions - countsBefore.submissions, 1);
  assert.equal(countsAfter.lookups - countsBefore.lookups, 0);
});

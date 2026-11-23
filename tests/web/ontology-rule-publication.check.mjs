import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR29 当前授权发布规则并按原修订回读", async (t) => {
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
  const csrf = fixture.cookies.find((cookie) => cookie.name === "senly_csrf");
  assert.ok(csrf);

  async function grant(text) {
    const response = await api.post(`${backend}/__simulation/control`, {
      headers: { "X-Simulation-Control": fixture.control_secret },
      data: { operation: "grant_rule_lifecycle", text },
    });
    assert.equal(response.status(), 200, await response.text());
  }

  async function write(path, data, key = randomUUID(), version) {
    return api.post(path, {
      data,
      headers: {
        Origin: origin,
        "X-CSRF-Token": csrf.value,
        "Idempotency-Key": key,
        ...(version === undefined ? {} : { "If-Match": version }),
      },
    });
  }

  const draft = {
    name: "门店归属与营业状态规则",
    kind: "COMPUTATION_RULE",
    inputs_text: "门店营业状态与组织归属",
    outputs_text: "门店归属组织与营业状态有效性",
    unit: "门店",
    subject: "当前组织门店",
    approval: "领域负责人复核",
    tool: "门店档案查询",
    unique_key: "store-organization-and-operating-state",
    completion_state: "保留当前门店组织及状态依据",
    description: "核对门店归属，营业状态按有效期管理",
  };
  assert.equal((await write("/api/v1/rules", draft)).status(), 403);
  await grant();
  const created = await write("/api/v1/rules", draft);
  assert.equal(created.status(), 201, await created.text());
  const { rule_id: ruleId } = await created.json();
  const path = `/api/v1/rules/${ruleId}`;
  const basis = {
    reason: "核对门店规则的发布修订",
    compatibility: "字段向后兼容",
    impact_snapshot: "本次发布涉及当前组织的门店归属定义",
    review: "已核对当前规则与对应组织",
  };
  assert.equal((await write(`${path}/publish`, basis)).status(), 403);
  await grant(ruleId);
  const csrfDenied = await api.post(`${path}/publish`, {
    data: basis,
    headers: { Origin: origin, "Idempotency-Key": randomUUID() },
  });
  assert.equal(csrfDenied.status(), 403, await csrfDenied.text());
  assert.equal((await csrfDenied.json()).code, "CSRF_REQUIRED");
  const validation = await write(`${path}/validate`, { reason: "核对输入与组织范围" });
  assert.equal(validation.status(), 200, await validation.text());
  const key = randomUUID();
  const stale = await write(`${path}/publish`, basis, key, '"2"');
  assert.equal(stale.status(), 409, await stale.text());
  assert.equal((await stale.json()).code, "ONTOLOGY_VERSION_CONFLICT");
  const published = await write(`${path}/publish`, basis, key, validation.headers().etag);
  assert.equal(published.status(), 200, await published.text());
  const publication = await published.json();
  assert.equal(publication.status, "Published");
  const readback = await api.get(`${path}?revision=${publication.version}`);
  assert.equal(readback.status(), 200, await readback.text());
  assert.deepEqual(await readback.json(), publication);
  const invalid = await write(
    `${path}/publish`, { ...basis, review: "复核意见已经变化" }, key, published.headers().etag,
  );
  assert.equal(invalid.status(), 409, await invalid.text());
  assert.equal((await invalid.json()).code, "IDEMPOTENCY_KEY_REUSED");

  const replacement = await api.patch(path, {
    data: { ...draft, description: "门店归属变更按照生效日期使用新定义" },
    headers: {
      Origin: origin,
      "X-CSRF-Token": csrf.value,
      "If-Match": published.headers().etag,
    },
  });
  assert.equal(replacement.status(), 200, await replacement.text());
  const nextDraft = await replacement.json();
  assert.equal(nextDraft.version, "2");
  assert.equal(nextDraft.status, "Draft");
  const newValidation = await write(`${path}/validate`, {
    reason: "核对变更生效日期和当前门店归属",
  }, randomUUID(), replacement.headers().etag);
  assert.equal(newValidation.status(), 200, await newValidation.text());
  const newPublication = await write(`${path}/publish`, basis, randomUUID(), newValidation.headers().etag);
  assert.equal(newPublication.status(), 200, await newPublication.text());
  const updated = await newPublication.json();
  for (const issued of [publication, updated]) {
    const response = await api.get(`${path}?revision=${issued.version}`);
    assert.equal(response.status(), 200, await response.text());
    assert.deepEqual(await response.json(), issued);
  }
});

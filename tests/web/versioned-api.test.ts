import assert from "node:assert/strict";
import { createServer } from "node:http";
import test from "node:test";
import { ApiClient, ApiError } from "../../apps/web/src/lib/api.ts";
import { validator } from "../../apps/web/src/lib/schema.ts";
import type { OrganizationView } from "@senly/contracts/identity";
import assets from "../../design/lld/assets.schema.json" with { type: "json" };
import catalog from "../../design/lld/catalog.schema.json" with { type: "json" };
import identity from "../../design/lld/identity.schema.json" with { type: "json" };

test("AC-C05 Given 正式资产与身份Schema When 编译全部定义 Then 完整引用可解析", () => {
  for (const document of [assets, catalog, identity]) {
    for (const name of Object.keys(document.$defs))
      assert.equal(typeof validator(document.$id, name), "function");
  }
});

test("AC-C05 Given SIMULATED版本化HTTP服务 When 写入 Then 发送准确版本、CSRF与幂等键并传播原错误", async (t) => {
  const identifier = "00000000-0000-4000-8000-000000000081";
  const document: OrganizationView = {
    environment_id: identifier,
    organization_id: identifier,
    resource_id: identifier,
    version: "2",
    created_by: identifier,
    created_at: "2026-11-11T00:00:00Z",
    updated_at: "2026-11-11T00:00:00Z",
    definition: {
      name: "SIMULATED版本化接口组织",
      code: "SIMULATED-API",
      kind: "DEPARTMENT",
      parent_organization_id: null,
      legal_entity_id: null,
      region_ref: null,
      owner_id: identifier,
      source: {
        source_system_id: identifier,
        external_id: "SIMULATED-API",
        source_version: "SIMULATED-api-v1",
        source_record_ref: "urn:senly:simulation:versioned-api",
      },
    },
    status: "Pending",
    verification_ref: null,
  };
  const requests: {
    path: string;
    method: string;
    version: string | undefined;
    body: unknown;
  }[] = [];
  const server = createServer(async (request, response) => {
    assert.equal(
      request.method,
      request.url === "/api/v1/simulated-versioned-patch" ||
        request.url === "/api/v1/simulated-patch-conflict"
        ? "PATCH"
        : "POST",
    );
    assert.equal(request.headers["x-csrf-token"], "SIMULATED-versioned-csrf");
    assert.equal(request.headers["idempotency-key"], "SIMULATED-versioned-key");
    const chunks: Buffer[] = [];
    for await (const chunk of request) chunks.push(Buffer.from(chunk));
    const body: unknown = JSON.parse(Buffer.concat(chunks).toString());
    requests.push({
      path: request.url!,
      method: request.method!,
      version: request.headers["if-match"],
      body,
    });
    response.setHeader("Content-Type", "application/json");
    response.setHeader("X-Senly-Environment-Mode", "SIMULATED");
    if (
      request.url === "/api/v1/simulated-version-conflict" ||
      request.url === "/api/v1/simulated-patch-conflict"
    ) {
      response.writeHead(409);
      response.end(
        JSON.stringify({
          code: "VERSION_CONFLICT",
          request_id: identifier,
          message: "SIMULATED原版本已经变化",
          recovery_action: "READ_CURRENT",
          retryable: false,
          related_refs: [],
        }),
      );
      return;
    }
    response.end(JSON.stringify(document));
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const origin = `http://127.0.0.1:${address.port}`;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);
  t.after(() => {
    globalThis.fetch = originalFetch;
  });
  const api = new ApiClient(() => "SIMULATED-versioned-csrf");
  const validate = validator<OrganizationView>(
    identity.$id,
    "OrganizationView",
  );
  const controller = new AbortController();
  const version = "9007199254740993";
  const result = await api.writeVersioned(
    "/api/v1/simulated-versioned-resource",
    { reason: "SIMULATED版本核查" },
    "SIMULATED-versioned-key",
    version,
    validate,
    controller.signal,
  );
  assert.deepEqual(result, document);
  assert.ok(requests[0]);
  assert.equal(requests[0].version, '"9007199254740993"');
  assert.deepEqual(requests[0].body, { reason: "SIMULATED版本核查" });
  await api.write(
    "/api/v1/simulated-original-write",
    {},
    "SIMULATED-versioned-key",
    validate,
    controller.signal,
  );
  assert.ok(requests[1]);
  assert.equal(requests[1].version, undefined);
  const patched = await api.patchVersioned(
    "/api/v1/simulated-versioned-patch",
    document.definition,
    "SIMULATED-versioned-key",
    version,
    validate,
    controller.signal,
  );
  assert.deepEqual(patched, document);
  assert.equal(requests[2]?.method, "PATCH");
  assert.equal(requests[2]?.version, '"9007199254740993"');
  assert.deepEqual(requests[2]?.body, document.definition);
  await assert.rejects(
    api.patchVersioned(
      "/api/v1/simulated-patch-conflict",
      document.definition,
      "SIMULATED-versioned-key",
      "1",
      validate,
      controller.signal,
    ),
    (error: unknown) =>
      error instanceof ApiError &&
      error.status === 409 &&
      error.envelope.code === "VERSION_CONFLICT",
  );
  await assert.rejects(
    api.writeVersioned(
      "/api/v1/simulated-version-conflict",
      {},
      "SIMULATED-versioned-key",
      "1",
      validate,
      controller.signal,
    ),
    (error: unknown) =>
      error instanceof ApiError &&
      error.status === 409 &&
      error.envelope.code === "VERSION_CONFLICT",
  );
  assert.equal(requests.length, 5);
  await assert.rejects(
    api.writeVersioned(
      "/api/v1/simulated-invalid-version",
      {},
      "SIMULATED-versioned-key",
      "0",
      validate,
      controller.signal,
    ),
    /版本/,
  );
  assert.equal(requests.length, 5);
  const missingCsrf = new ApiClient(() => "");
  await assert.rejects(
    missingCsrf.writeVersioned(
      "/api/v1/simulated-missing-csrf",
      {},
      "SIMULATED-versioned-key",
      "1",
      validate,
      controller.signal,
    ),
    /CSRF/,
  );
  controller.abort();
  await assert.rejects(
    api.writeVersioned(
      "/api/v1/simulated-aborted",
      {},
      "SIMULATED-versioned-key",
      "1",
      validate,
      controller.signal,
    ),
    (error: unknown) => error instanceof Error && error.name === "AbortError",
  );
  assert.equal(requests.length, 5);
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ModelVerificationPage } from "../../apps/web/src/features/model_gateway/ManagementPages";
import {
  api,
  context,
  id,
  modelFixture,
  mount,
  params,
  startServer,
} from "./model-test-harness";
import { runView } from "./runtime-fixtures";

test("M03 模型验证读取当前配置与已登记验证记录", async (t) => {
  const verification = {
    environment_id: id(5),
    organization_id: id(2),
    verification_id: id(70),
    resource_kind: "MODEL",
    resource_id: id(6),
    revision: "1",
    profile_ref: id(71),
    run_id: id(72),
    call_ids: [id(73)],
    status: "Passed",
    checks: [
      {
        check_id: "endpoint",
        required: true,
        status: "Passed",
        checked_at: "2026-01-01T00:00:00Z",
        evidence_refs: [id(74)],
        reason_ref: null,
        error: null,
      },
    ],
    result_ref: id(75),
    error: null,
  };
  const server = await startServer((request, respond) => {
    if (request.path === `/api/v1/models/${id(6)}`) {
      respond(modelFixture());
      return true;
    }
    if (request.path === `/api/v1/models/${id(6)}/verifications`) {
      respond([verification]);
      return true;
    }
    if (request.path === `/api/v1/models/${id(6)}/verifications/${id(70)}/review`) {
      respond({
        environment_id: id(5),
        organization_id: id(2),
        review_id: id(76),
        model_id: id(6),
        revision: "1",
        run_id: id(72),
        verification_id: id(70),
        decision: "CONFIRM",
        reason: "SIMULATED原供应商回执已核对",
        confirmed: true,
        actor_id: id(1),
        created_at: "2026-01-01T00:00:00Z",
        version: "2",
      });
      return true;
    }
    if (request.path === "/api/v1/asset-revisions") {
      respond({ items: [], next_cursor: null, as_of: "2026-01-01T00:00:00Z" });
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <ModelVerificationPage
      api={api()}
      context={context("M03")}
      params={params({ model: id(6), verification: id(70) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText("当前服务与核查记录", {}, { timeout: 15000 });
  await mounted.screen.findByText(
    id(70),
    { selector: "code", exact: true },
    { timeout: 15000 },
  );
  assert.ok(
    mounted.screen.getByRole("option", { name: `${id(70)} · 验证通过` }),
  );
  assert.ok(mounted.screen.getByRole("button", { name: "执行验证" }));
  await mounted.screen.findByText("SIMULATED原供应商回执已核对");
  assert.equal(
    (mounted.screen.getByLabelText("验证记录") as HTMLSelectElement).value,
    id(70),
  );
});

test("M03 使用已发布配置提交固定输入与预算", async (t) => {
  const model = modelFixture();
  const revision = {
    environment_id: id(5),
    organization_id: id(2),
    asset_revision_id: id(80),
    asset_id: id(81),
    version: "5",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(1),
    updated_at: "2026-01-01T00:00:00Z",
    revision: "1",
    kind: "MODEL_VERIFICATION_PROFILE",
    schema_version: "1.0.0",
    content_ref: id(82),
    checksum: "a".repeat(64),
    status: "Published",
    review_state: "Approved",
    review_ref: id(83),
    evaluation_ref: id(84),
    manifest_ref: id(91),
  };
  const profile = {
    kind: "MODEL_VERIFICATION_PROFILE",
    name: "SIMULATED验证配置",
    owner_id: id(1),
    model_id: id(6),
    model_revision: "1",
    configuration: model.definition,
    capability: "LLM",
    input_ref: id(85),
    input_checksum: "b".repeat(64),
    purpose: "SIMULATED管理",
    scope_ref: id(2),
    budget_scope_id: id(86),
    endpoint: {
      environment_id: id(5),
      organization_id: id(2),
      endpoint_ref: model.definition.endpoint_ref,
      mode: "SIMULATED",
      provider: model.definition.provider,
      region: model.definition.region,
      base_url: "http://127.0.0.1:1234/",
      credential_purpose: "model.call",
      timeout_ms: model.definition.timeout_ms,
      max_response_bytes: 10000,
    },
    tokenizer: {
      tokenizer_ref: id(87),
      encoding_name: "cl100k_base",
      library_version: "0.14.0",
      source_ref: id(88),
      source_version: "1",
    },
    capacity: { input_tokens: 100, output_tokens: 10, context_tokens: 110 },
    pricing: {
      pricing_version: model.definition.pricing_version,
      currency: "CNY",
      source_ref: id(89),
      source_version: "1",
      usage_mapping_ref: model.definition.usage_mapping_ref,
      rates: [
        {
          source_field: "request_count",
          native_unit: model.definition.native_unit,
          unit_amount: "1",
          unit_quantity: "1",
        },
      ],
      rounding: "ROUND_HALF_EVEN",
    },
    max_output_tokens: 10,
    reservation_amount: "1",
    required_checks: [{ check_id: "endpoint", required: true }],
    valid_from: "2026-01-01T00:00:00Z",
    expires_at: "2027-01-01T00:00:00Z",
    evidence_refs: ["SIMULATED配置依据"],
  };
  const server = await startServer((request, respond) => {
    if (request.path === `/api/v1/models/${id(6)}/verify`) {
      respond(
        {
          ...model,
          version: "2",
          verification_state: "Pending",
          verification_ref: id(90),
        },
        202,
      );
      return true;
    }
    if (request.path === `/api/v1/models/${id(6)}`) {
      respond(model);
      return true;
    }
    if (request.path === `/api/v1/models/${id(6)}/verifications`) {
      respond([]);
      return true;
    }
    if (request.path === "/api/v1/asset-revisions") {
      respond({
        items: [revision],
        next_cursor: null,
        as_of: "2026-01-01T00:00:00Z",
      });
      return true;
    }
    if (request.path === `/api/v1/asset-revisions/${id(80)}/content`) {
      respond({
        revision,
        content: {
          environment_id: id(5),
          organization_id: id(2),
          content_id: id(82),
          kind: revision.kind,
          schema_version: "1.0.0",
          schema_ref: "SIMULATED-profile",
          content: profile,
          checksum: revision.checksum,
          created_at: revision.created_at,
          created_by: id(1),
        },
      });
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <ModelVerificationPage
      api={api()}
      context={context("M03")}
      params={params({ model: id(6) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByRole(
    "option",
    { name: "SIMULATED验证配置" },
    { timeout: 15000 },
  );
  mounted.fireEvent.change(mounted.screen.getByLabelText("验证配置"), {
    target: { value: id(80) },
  });
  mounted.fireEvent.click(
    mounted.screen.getByRole("button", { name: "执行验证" }),
  );
  await mounted.waitFor(() =>
    assert.ok(server.requests.some((item) => item.path.endsWith("/verify"))),
  );
  const sent = server.requests.find((item) => item.path.endsWith("/verify"));
  assert.deepEqual(sent?.body, {
    revision: "1",
    profile_ref: id(80),
    input_ref: id(85),
    scope_ref: id(2),
    budget_scope_id: id(86),
  });
});

test("M03 等待状态保留原运行与空结果", async (t) => {
  const server = await startServer((request, respond) => {
    if (request.path === `/api/v1/models/${id(6)}`) {
      respond(modelFixture());
      return true;
    }
    if (request.path === `/api/v1/models/${id(6)}/verifications`) {
      respond([
        {
          environment_id: id(5),
          organization_id: id(2),
          verification_id: id(92),
          resource_kind: "MODEL",
          resource_id: id(6),
          revision: "1",
          profile_ref: id(80),
          run_id: id(93),
          call_ids: [],
          status: "Pending",
          checks: [],
          result_ref: null,
          error: null,
        },
      ]);
      return true;
    }
    if (request.path === "/api/v1/asset-revisions") {
      respond({ items: [], next_cursor: null, as_of: "2026-01-01T00:00:00Z" });
      return true;
    }
    if (request.path === `/api/v1/runs/${id(93)}`) {
      respond(runView({ run_id: id(93), execution_state: "Cancelled" }));
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <ModelVerificationPage
      api={api()}
      context={context("M03")}
      params={params({ model: id(6) })}
      workbench="developer"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText("结果尚未生成", {}, { timeout: 15000 });
  await mounted.screen.findByText("运行已取消", {}, { timeout: 15000 });
  assert.equal(
    mounted.screen.getByRole("link", { name: "查看运行" }).getAttribute("href"),
    `/R02?run=${id(93)}`,
  );
});

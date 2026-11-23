import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { UsageDetailPage } from "../../apps/web/src/features/model_gateway/UsagePages";
import {
  api,
  context,
  id,
  mount,
  params,
  startServer,
} from "./model-test-harness";

test("U04 调用计量详情保留 call_id、原生用量与预占", async (t) => {
  const call = {
    schema_version: "1.0.0",
    environment_id: id(5),
    organization_id: id(2),
    version: "3",
    created_at: "2026-01-01T00:00:00Z",
    created_by: id(1),
    updated_at: "2026-01-01T00:00:01Z",
    call_id: id(80),
    run_id: id(81),
    step_id: id(82),
    parent_call_id: null,
    application_id: id(62),
    execution_manifest_id: id(83),
    attribution: {
      initiator_type: "EMPLOYEE",
      initiator_id: id(1),
      executor_id: id(1),
      initiator_employee_id: id(1),
      service_principal_id: null,
      owner_org_id: id(2),
      department_id: null,
      responsible_employee_id: null,
      cost_center_id: null,
      organization_snapshot_ref: id(84),
      trigger_origin: "INTERACTIVE",
      schedule_id: null,
      delegation_id: null,
    },
    configuration: {
      model_id: id(6),
      model_revision: "1",
      model_version: "SIMULATED-v1",
      configuration_ref: id(85),
      pricing_version: id(18),
      provider: "SIMULATED提供方",
      endpoint_ref: id(8),
      region: "SIMULATED区域",
      credential_ref: id(9),
      credential_version: id(86),
    },
    purpose: "SIMULATED管理",
    request_id: id(87),
    trace_id: "a".repeat(32),
    span_id: "b".repeat(16),
    provider_request_id: "SIMULATED-provider-request",
    send_state: "Sent",
    usage_state: "Known",
    sent_at: "2026-01-01T00:00:00Z",
    finished_at: "2026-01-01T00:00:01Z",
    request_ref: "request:1",
    response_ref: "response:1",
    raw_usage_ref: "usage:1",
    usage_definition_ref: id(88),
    native_usage: [
      {
        source_field: "input_tokens",
        native_unit: "token",
        quantity: "120",
        state: "Known",
        category: "INPUT",
        accounting_role: "TOTAL",
        included_in: [],
        reason: null,
        evidence_ref: "usage:1",
      },
    ],
    actual_amount: "1.25",
    currency: "CNY",
    cost_source_ref: "price:1",
    reservations: [
      {
        scope_id: id(40),
        call_id: id(80),
        amount: "1.00",
        currency: "CNY",
        status: "Settled",
        version: "2",
        estimate_basis_ref: id(18),
        settled_amount: "1.25",
        resolution_ref: id(89),
      },
    ],
    reconciliation_ref: null,
    correction_refs: [],
    error: null,
  };
  let denied = false;
  let wrongScope = false;
  let unknown = false;
  const server = await startServer((request, respond) => {
    if (request.path === `/api/v1/usage/calls/${id(80)}`) {
      if (denied) {
        respond(
          {
            code: "ACCESS_DENIED",
            message: "无权读取",
            request_id: id(90),
            recovery_action: "READ_CURRENT",
            retryable: false,
            related_refs: [],
          },
          403,
        );
      } else if (wrongScope) respond({ ...call, organization_id: id(91) });
      else if (unknown)
        respond({
          ...call,
          send_state: "SendUnknown",
          usage_state: "Unknown",
          actual_amount: null,
          native_usage: [],
          response_ref: null,
          raw_usage_ref: null,
          finished_at: null,
        });
      else respond(call);
      return true;
    }
    return false;
  });
  t.after(server.cleanup);
  const mounted = await mount(
    server.origin,
    <UsageDetailPage
      api={api()}
      context={context("U04")}
      params={params({ call: id(80) })}
      workbench="governance"
    />,
  );
  t.after(mounted.cleanup);
  await mounted.screen.findByText("input_tokens", {}, { timeout: 15000 });
  assert.ok(mounted.screen.getAllByText(id(80), { exact: false }).length > 0);
  assert.ok(mounted.screen.getAllByText("1.25").length > 0);
  const runLink = mounted.screen.getByRole("link", { name: "查看本次 Run" });
  const runParams = new URLSearchParams(
    runLink.getAttribute("href")?.split("?")[1],
  );
  assert.equal(runParams.get("run"), id(81));
  assert.equal(runParams.get("return"), `/U04?call=${id(80)}`);
  unknown = true;
  mounted.fireEvent.click(
    mounted.screen.getByRole("button", { name: "刷新调用" }),
  );
  await mounted.screen.findByText("供应商未返回原生用量，费用保持待核对。");
  assert.ok(mounted.screen.getAllByText("待核对").length > 0);
  unknown = false;
  wrongScope = true;
  mounted.fireEvent.click(
    mounted.screen.getByRole("button", { name: "刷新调用" }),
  );
  await mounted.screen.findByText("调用记录与当前范围不一致");
  assert.equal(mounted.screen.queryByText("input_tokens"), null);
  wrongScope = false;
  denied = true;
  mounted.fireEvent.click(
    mounted.screen.getByRole("button", { name: "刷新调用" }),
  );
  await mounted.screen.findByText("无权读取");
  assert.equal(mounted.screen.queryByText("input_tokens"), null);
});

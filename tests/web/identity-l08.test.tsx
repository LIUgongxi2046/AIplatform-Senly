import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { AccessRequestScreen } from "../../apps/web/src/features/identity/IdentityManagementScreens";
import {
  baseContext,
  ids,
  renderIdentityScreen,
} from "./identity-render-harness";

const saved = {
  environment_id: ids.environment,
  organization_id: ids.organization,
  resource_id: "00000000-0000-4000-8000-000000000301",
  version: "1",
  created_by: ids.principal,
  created_at: "2026-11-17T00:00:00Z",
  updated_at: "2026-11-17T00:00:00Z",
  grant_id: "00000000-0000-4000-8000-000000000301",
  definition: {
    boundary: {
      subject_kind: "EMPLOYEE",
      subject_id: ids.principal,
      resource_kind: "BUSINESS_OBJECT",
      resource_id: "00000000-0000-4000-8000-000000000302",
      resource_revision: "1",
      actions: ["read"],
      scope_ref: ids.scope,
      purpose: "SIMULATED库存核查",
      valid_from: "2026-11-17T00:00:00Z",
      expires_at: "2026-11-18T00:00:00Z",
      source_permission_ref: null,
    },
    approver_id: "00000000-0000-4000-8000-000000000303",
    policy_ref: "00000000-0000-4000-8000-000000000304",
    separation_policy_ref: "00000000-0000-4000-8000-000000000305",
    replaces_grant_id: null,
    reason: "SIMULATED库存核查申请",
  },
  requested_by: ids.principal,
  requested_at: "2026-11-17T00:00:00Z",
  status: "Pending",
  effective: false,
  policy_version: "1",
  decision_ref: null,
  decided_by: null,
  decided_at: null,
  approved_scope_ref: null,
  approved_expires_at: null,
  verification_state: "NOT_RUN",
  verification_ref: null,
  separation_check_ref: null,
  source_check_ref: null,
  revocation_ref: null,
  revoked_at: null,
  consumer_set_snapshot_ref: null,
  effect_receipts: [],
};

test("L08 资源访问申请提交真实写入并显示申请编号", async (t) => {
  const { screen, fireEvent, waitFor, requests } = await renderIdentityScreen(
    t,
    <AccessRequestScreen {...baseContext("L08")} />,
    (request) => {
      assert.equal(request.method, "POST");
      assert.equal(request.path, "/api/v1/resource-authorizations");
      return { status: 201, body: saved };
    },
  );
  fireEvent.change(screen.getByLabelText("业务对象编号"), {
    target: { value: saved.definition.boundary.resource_id },
  });
  fireEvent.change(screen.getByLabelText("审批人"), {
    target: { value: saved.definition.approver_id },
  });
  fireEvent.change(screen.getByLabelText("政策引用"), {
    target: { value: saved.definition.policy_ref },
  });
  fireEvent.change(screen.getByLabelText("职责分离策略"), {
    target: { value: saved.definition.separation_policy_ref },
  });
  fireEvent.change(screen.getByLabelText("申请理由"), {
    target: { value: saved.definition.reason },
  });
  fireEvent.click(screen.getByRole("button", { name: "登记访问申请" }));
  await waitFor(() =>
    assert.ok(screen.getByText(/访问申请已登记/)),
  );
  assert.equal(requests.length, 1);
  assert.deepEqual(
    (requests[0]?.body as { boundary: { resource_kind: string } }).boundary
      .resource_kind,
    "BUSINESS_OBJECT",
  );
});

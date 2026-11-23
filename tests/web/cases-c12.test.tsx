import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { HandoffCreationPage } from "../../apps/web/src/features/cases/HandoffCreationPage";
import {
  baseWorkbench,
  caseId,
  context,
  investigationProfile,
  makeApi,
  principalId,
  renderCasesPage,
} from "./cases-harness";

const mapping = {
  environment_id: "00000000-0000-4000-8000-000000000001",
  organization_id: "00000000-0000-4000-8000-000000000002",
  resource_id: "00000000-0000-4000-8000-000000000080",
  version: "1",
  created_by: principalId,
  created_at: "2026-11-17T00:00:00Z",
  updated_at: "2026-11-17T00:00:00Z",
  principal_id: principalId,
  status: "Active",
  authentication_version: "1",
  policy_version: "1",
  tokens_valid_after: "2026-11-17T00:00:00Z",
  verification_ref: "00000000-0000-4000-8000-000000000086",
  superseded_by: null,
  definition: {
    identity_provider_id: "00000000-0000-4000-8000-000000000081",
    external_subject: "SIMULATED-receiver",
    employee_id: "EMP-003128",
    display_name: "陈嘉宁",
    employment_state: "Active",
    memberships: [
      {
        organization_id: "00000000-0000-4000-8000-000000000002",
        membership_id: "00000000-0000-4000-8000-000000000082",
        position_id: "00000000-0000-4000-8000-000000000084",
        legal_entity_id: null,
        store_id: null,
        cost_center_id: null,
        role_ids: [],
        valid_from: "2026-01-01T00:00:00Z",
        valid_until: null,
        source: {
          source_system_id: "00000000-0000-4000-8000-000000000083",
          external_id: "SIMULATED-receiver",
          source_version: "1",
          source_record_ref: "urn:senly:simulation:identity",
        },
        decision_ref: "00000000-0000-4000-8000-000000000085",
      },
    ],
    allowed_client_ids: ["SIMULATED-client"],
    source: {
      source_system_id: "00000000-0000-4000-8000-000000000083",
      external_id: "SIMULATED-receiver",
      source_version: "1",
      source_record_ref: "urn:senly:simulation:identity",
    },
  },
};

test("C12 跨岗交接选择真实接收人并显示提交交接表单", async (t) => {
  const api = makeApi();
  const view = await renderCasesPage(
    <HandoffCreationPage
      context={context}
      api={api}
      params={new URLSearchParams({ case: caseId })}
      workbench="employee"
    />,
    (url) => {
      if (url.pathname === `/api/v1/cases/${caseId}/workbench`)
        return baseWorkbench(investigationProfile());
      if (url.pathname === "/api/v1/identity-mappings")
        return {
          items: [mapping],
          next_cursor: null,
          as_of: "2026-11-17T00:00:00Z",
        };
      throw new Error("未登记的测试请求 " + url.pathname);
    },
    `/C12?case=${caseId}`,
  );
  t.after(view.close);
  assert.ok(await view.screen.findByText("提交交接"));
  assert.ok(view.screen.getByLabelText("接收人"));
  assert.ok(view.screen.getByLabelText("交接原因"));
  assert.ok(view.screen.getAllByText("陈嘉宁（EMP-003128）").length > 0);
});

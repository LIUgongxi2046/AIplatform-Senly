import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { IdentityDetailPage } from "../../apps/web/src/features/identity/IdentityDetailPage";
import { baseContext, ids, renderIdentityScreen } from "./identity-render-harness";

const mapping = {
  environment_id: ids.environment,
  organization_id: ids.organization,
  resource_id: ids.principal,
  version: "3",
  created_by: ids.principal,
  created_at: "2026-11-17T00:00:00Z",
  updated_at: "2026-11-17T00:00:00Z",
  principal_id: "00000000-0000-4000-8000-000000000202",
  status: "Active",
  authentication_version: "2",
  policy_version: "5",
  tokens_valid_after: "2026-11-17T00:00:00Z",
  verification_ref: "00000000-0000-4000-8000-000000000205",
  superseded_by: null,
  definition: {
    identity_provider_id: "00000000-0000-4000-8000-000000000203",
    external_subject: "SIMULATED-subject-g03",
    employee_id: "EMP-SIM-03",
    display_name: "SIMULATED王静",
    employment_state: "Active",
    memberships: [
      {
        membership_id: ids.membership,
        organization_id: ids.organization,
        position_id: ids.position,
        legal_entity_id: null,
        store_id: null,
        cost_center_id: null,
        role_ids: [],
        valid_from: "2026-01-01T00:00:00Z",
        valid_until: null,
        source: {
          source_system_id: "00000000-0000-4000-8000-000000000204",
          external_id: "SIMULATED-g03",
          source_version: "1",
          source_record_ref: "urn:senly:simulation:g03",
        },
        decision_ref: "00000000-0000-4000-8000-000000000206",
      },
    ],
    allowed_client_ids: ["senly-web-simulation"],
    source: {
      source_system_id: "00000000-0000-4000-8000-000000000204",
      external_id: "SIMULATED-g03",
      source_version: "1",
      source_record_ref: "urn:senly:simulation:g03",
    },
  },
};

test("G03 身份映射详情读取指定员工并显示版本与任职", async (t) => {
  const { screen, waitFor, requests } = await renderIdentityScreen(
    t,
    <IdentityDetailPage
      {...baseContext("G03")}
      params={new URLSearchParams({ employee: ids.principal })}
    />,
    () => ({ body: mapping }),
  );
  await waitFor(() => assert.ok(screen.getByText("SIMULATED王静")));
  assert.equal(requests[0]?.path, `/api/v1/identity-mappings/${ids.principal}`);
  assert.ok(screen.getByText("EMP-SIM-03"));
  assert.ok(screen.getByText("身份映射编号"));
  assert.ok(screen.getByRole("link", { name: "完整授权历史" }));
});

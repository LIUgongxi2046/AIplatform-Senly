import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { IdentityDirectoryPage } from "../../apps/web/src/features/identity/IdentityDirectoryPage";
import { baseContext, ids, renderIdentityScreen } from "./identity-render-harness";

const mapping = {
  environment_id: ids.environment,
  organization_id: ids.organization,
  resource_id: "00000000-0000-4000-8000-000000000201",
  version: "1",
  created_by: ids.principal,
  created_at: "2026-11-17T00:00:00Z",
  updated_at: "2026-11-17T00:00:00Z",
  principal_id: "00000000-0000-4000-8000-000000000202",
  status: "Active",
  authentication_version: "1",
  policy_version: "1",
  tokens_valid_after: "2026-11-17T00:00:00Z",
  verification_ref: "00000000-0000-4000-8000-000000000205",
  superseded_by: null,
  definition: {
    identity_provider_id: "00000000-0000-4000-8000-000000000203",
    external_subject: "SIMULATED-subject-g01",
    employee_id: "EMP-SIM-01",
    display_name: "SIMULATED李晓晴",
    employment_state: "Active",
    memberships: [],
    allowed_client_ids: ["senly-web-simulation"],
    source: {
      source_system_id: "00000000-0000-4000-8000-000000000204",
      external_id: "SIMULATED-g01",
      source_version: "1",
      source_record_ref: "urn:senly:simulation:g01",
    },
  },
};

test("G01 组织与权限读取当前范围员工目录并提供详情入口", async (t) => {
  const { screen, waitFor, requests } = await renderIdentityScreen(
    t,
    <IdentityDirectoryPage {...baseContext("G01")} />,
    () => ({
      body: {
        items: [mapping],
        next_cursor: null,
        as_of: "2026-11-17T00:00:00Z",
      },
    }),
  );
  await waitFor(() => assert.ok(screen.getByText("SIMULATED李晓晴")));
  assert.equal(requests[0]?.path, "/api/v1/identity-mappings");
  assert.equal(requests[0]?.query.get("limit"), "8");
  assert.ok(screen.getByRole("link", { name: "SIMULATED李晓晴" }));
});

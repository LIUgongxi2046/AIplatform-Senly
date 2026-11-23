import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { useLocation } from "react-router";
import { CredentialReferenceScreen } from "../../apps/web/src/features/identity/IdentityManagementScreens";
import { baseContext, renderIdentityScreen } from "./identity-render-harness";

test("SIMULATED 凭证目录使用服务端总数和游标", async (t) => {
  const id = "00000000-0000-4000-8000-000000000030";
  const credentialRef = "00000000-0000-4000-8000-000000000031";
  function Location() {
    const location = useLocation();
    return <output aria-label="当前位置">{location.pathname}{location.search}</output>;
  }
  const date = "2026-11-17T00:00:00Z";
  const { screen, fireEvent, waitFor, requests } = await renderIdentityScreen(t,
    <><CredentialReferenceScreen {...baseContext("G06")} /><Location /></>,
    (request) => {
      const second = request.query.get("cursor") === "next-page";
      return { body: { items: [{
        environment_id: "00000000-0000-4000-8000-000000000001", organization_id: "00000000-0000-4000-8000-000000000002", resource_id: id, version: "1", created_by: id, created_at: date, updated_at: date,
        definition: { credential_ref: credentialRef, name: second ? "第二页凭证" : "第一页凭证", provider_ref: id, consumer_ids: [id], owner_id: id, purpose: "SIMULATED", scope_ref: id, valid_from: date, valid_until: "2027-11-17T00:00:00Z", rotation_policy_ref: id, retention_policy_ref: id },
        state: "Pending", current_version_id: null, pending_version_id: null, last_rotated_at: null, next_rotation_at: null, verification_ref: null, recovery_condition_ref: null, consumer_set_snapshot_ref: null, effect_receipts: [], versions: [],
      }], next_cursor: second ? null : "next-page", as_of: date, total_count: "9" } };
    },
  );
  await screen.findByText("第一页凭证");
  assert.ok(screen.getByText("共 9 条"));
  assert.equal(requests[0]?.query.get("limit"), "8");
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await screen.findByText("第二页凭证");
  await waitFor(() => assert.ok(requests.some((request) => request.query.get("cursor") === "next-page")));
  assert.ok(screen.getByText("共 9 条"));
  fireEvent.click(screen.getByRole("button", { name: "第二页凭证" }));
  assert.equal(screen.getByLabelText("当前位置").textContent, `/M08?credential_ref=${credentialRef}`);
});

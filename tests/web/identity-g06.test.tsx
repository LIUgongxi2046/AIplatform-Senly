import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { CredentialReferenceScreen } from "../../apps/web/src/features/identity/IdentityManagementScreens";
import { baseContext, renderIdentityScreen } from "./identity-render-harness";

test("G06 凭证引用读取当前范围并显示空表与筛选", async (t) => {
  const { screen, waitFor, requests } = await renderIdentityScreen(
    t,
    <CredentialReferenceScreen {...baseContext("G06")} />,
    () => ({
      body: {
        items: [],
        next_cursor: null,
        as_of: "2026-11-17T00:00:00Z",
      },
    }),
  );
  await waitFor(() => assert.ok(screen.getByText("没有找到相关记录")));
  assert.equal(requests[0]?.path, "/api/v1/credential-references");
  assert.ok(screen.getByRole("heading", { name: "凭证引用" }));
  assert.ok(screen.getByLabelText("搜索记录"));
});

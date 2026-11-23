import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SupplierProfilePage } from "../../apps/web/src/features/suppliers/SupplierProfilePage";
import {
  installFetch,
  profileView,
  props,
  renderPage,
} from "./suppliers-harness.tsx";

test("I13 读取供应商资料列表", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/suppliers/profiles?")) {
      return {
        body: { items: [profileView()], next_cursor: null, total: 1 },
      };
    }
    return undefined;
  });
  await renderPage(<SupplierProfilePage {...props()} />, "/I13");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "供应商资料" })),
  );
  assert.ok(
    calls.some((call) => call.path.startsWith("/api/v1/suppliers/profiles?limit=8")),
  );
  assert.ok(screen.getByText("华南医药供应有限公司"));
  assert.ok(screen.getByText("SUP-00246"));
  assert.ok(screen.getByText("2027-06-30"));
  assert.ok(screen.getByText("待复核"));
});

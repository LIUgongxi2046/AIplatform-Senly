import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SupplierReviewPage } from "../../apps/web/src/features/suppliers/SupplierReviewPage";
import {
  installFetch,
  materialView,
  profileView,
  props,
  renderPage,
} from "./suppliers-harness.tsx";

test("I14 读取供应商资料核查上下文", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/suppliers/profiles/")) {
      return { body: profileView() };
    }
    if (call.path.startsWith("/api/v1/suppliers/materials?")) {
      return { body: { items: [materialView()], next_cursor: null, total: 1 } };
    }
    return undefined;
  });
  await renderPage(
    <SupplierReviewPage {...props("supplier=58000000-0000-4000-8000-000000000001")} />,
    "/I14?supplier=58000000-0000-4000-8000-000000000001",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "供应商资料核查" })),
  );
  assert.ok(
    calls.some((call) =>
      call.path.startsWith("/api/v1/suppliers/profiles/58000000-0000-4000-8000-000000000001"),
    ),
  );
  const supplier = screen.getByRole("heading", { name: "华南医药供应有限公司" });
  assert.ok(supplier.parentElement?.textContent?.includes("v2.3"));
  assert.equal(
    screen.getByText("原文位置", { selector: "dt" }).nextElementSibling
      ?.textContent,
    "经营资质.pdf 第 2 页",
  );
});

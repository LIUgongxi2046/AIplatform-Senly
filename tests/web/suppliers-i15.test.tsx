import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SupplierSubmissionPage } from "../../apps/web/src/features/suppliers/SupplierSubmissionPage";
import {
  installFetch,
  props,
  renderPage,
  submissionContext,
} from "./suppliers-harness.tsx";

test("I15 读取采购资料提交上下文", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/suppliers/submissions?")) {
      return { body: submissionContext() };
    }
    return undefined;
  });
  await renderPage(
    <SupplierSubmissionPage {...props("supplier=58000000-0000-4000-8000-000000000001&material=59000000-0000-4000-8000-000000000001")} />,
    "/I15?supplier=58000000-0000-4000-8000-000000000001&material=59000000-0000-4000-8000-000000000001",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "采购资料提交" })),
  );
  assert.ok(
    calls.some((call) => call.path.startsWith("/api/v1/suppliers/submissions?supplier_id=")),
  );
  const supplier = screen.getByRole("heading", { name: "华南医药供应有限公司" });
  assert.ok(supplier.parentElement?.textContent?.includes("v2.3"));
});

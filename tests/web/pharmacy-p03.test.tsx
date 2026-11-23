import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { PharmacyReviewPage } from "../../apps/web/src/features/pharmacy/PharmacyReviewPage";
import {
  installFetch,
  props,
  reviewContext,
  renderPage,
} from "./pharmacy-harness.tsx";

test("P03 读取药师资料复核上下文", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/pharmacy/reviews/")) {
      return { body: reviewContext() };
    }
    return undefined;
  });
  await renderPage(
    <PharmacyReviewPage {...props("material=57000000-0000-4000-8000-000000000001")} />,
    "/P03?material=57000000-0000-4000-8000-000000000001",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "药师资料复核" })),
  );
  assert.ok(
    calls.some((call) =>
      call.path.startsWith("/api/v1/pharmacy/reviews/57000000-0000-4000-8000-000000000001"),
    ),
  );
  assert.ok(screen.getAllByText("DOC-v6.1").length > 0);
  assert.ok(screen.getAllByText("商品资料库").length > 0);
});

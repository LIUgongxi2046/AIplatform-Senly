import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SyncBatchDetailPage } from "../../apps/web/src/features/data/SyncBatchDetailPage";
import {
  installFetch,
  props,
  renderPage,
  syncBatchView,
} from "./data-harness.tsx";

test("N05 读取同步批次详情与处理链路", async () => {
  const calls = installFetch((call) => {
    if (
      call.method === "GET" &&
      call.path === "/api/v1/data/batches/BATCH-INV-1108-1010"
    ) {
      return { body: syncBatchView() };
    }
    return undefined;
  });
  await renderPage(
    <SyncBatchDetailPage {...props("batch=BATCH-INV-1108-1010")} />,
    "/N05",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("同步批次详情")));
  assert.ok(screen.getByText("BATCH-INV-1108-1010"));
  assert.ok(screen.getByText("1 · 读取来源"));
  assert.ok(
    calls.some(
      (call) => call.path === "/api/v1/data/batches/BATCH-INV-1108-1010",
    ),
  );
});

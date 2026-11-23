import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SyncBatchListPage } from "../../apps/web/src/features/data/SyncBatchListPage";
import {
  installFetch,
  props,
  renderPage,
  syncBatchPage,
  syncBatchView,
} from "./data-harness.tsx";

test("N04 读取同步批次列表", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/data/batches?")) {
      return {
        body: syncBatchPage([
          syncBatchView(),
          syncBatchView({
            batch_id: "BATCH-SUP-1108-0830",
            source_name: "供应商资质档案",
            status: "PARTIAL",
            status_label: "部分失败",
            quarantined: 5,
          }),
        ]),
      };
    }
    return undefined;
  });
  await renderPage(<SyncBatchListPage {...props("")} />, "/N04");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText(/BATCH-INV-1108-1010/)));
  assert.ok(screen.getByText(/BATCH-SUP-1108-0830/));
  assert.ok(
    calls.some((call) => call.path.startsWith("/api/v1/data/batches?")),
  );
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { EvidencePage } from "../../apps/web/src/features/fulfillment/EvidencePage";
import {
  executionRecordView,
  installFetch,
  props,
  receiptEvidenceView,
  renderPage,
  submissionView,
} from "./fulfillment-harness.tsx";

test("I09 读取回执证据与完整事件链", async () => {
  const calls = installFetch((call) => {
    if (call.path === `/api/v1/fulfillment/submissions/${"41000000-0000-4000-8000-000000000001"}`) {
      return { body: submissionView() };
    }
    if (
      call.path ===
      `/api/v1/fulfillment/submissions/${"41000000-0000-4000-8000-000000000001"}/evidence`
    ) {
      return { body: receiptEvidenceView() };
    }
    if (
      call.path ===
      `/api/v1/fulfillment/submissions/${"41000000-0000-4000-8000-000000000001"}/execution`
    ) {
      return { body: executionRecordView() };
    }
    return undefined;
  });
  await renderPage(
    <EvidencePage {...props("request=41000000-0000-4000-8000-000000000001")} />,
    "/I09",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "单据回执证据" })));
  assert.ok(
    calls.some((call) => call.path.includes("/evidence")),
  );
  assert.ok(calls.some((call) => call.path.includes("/execution")));
  assert.ok(screen.getByText("单据 DO-1107-0248 已创建"));
  assert.ok(screen.getByText("证据完整性检查"));
  assert.ok(screen.getByText("完整"));
});

test("I09 尚未取得回执时显示空状态", async () => {
  installFetch((call) => {
    if (call.path === `/api/v1/fulfillment/submissions/${"41000000-0000-4000-8000-000000000001"}`) {
      return { body: submissionView({ request_id: null, document: null }) };
    }
    return undefined;
  });
  await renderPage(
    <EvidencePage {...props("request=41000000-0000-4000-8000-000000000001")} />,
    "/I09",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText("当前业务尚未取得原系统回执证据。")),
  );
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { AcceptanceRecordPage } from "../../apps/web/src/features/acceptance/AcceptanceRecordPage";
import {
  acceptanceView,
  installFetch,
  itemPage,
  itemView,
  props,
  renderPage,
} from "./group9-harness.tsx";

const ID = "44444444-4444-4444-8444-444444444444";

test("B13 读取验收记录与断言并显示复核表单", async () => {
  const calls = installFetch((call) => {
    if (call.path === `/api/v1/acceptances/${ID}`) {
      return { body: acceptanceView() };
    }
    if (call.path === `/api/v1/acceptances/${ID}/items`) {
      return { body: itemPage([itemView()]) };
    }
    return undefined;
  });
  await renderPage(
    <AcceptanceRecordPage {...props(`scene=SCENE-REPORT&acceptance=${ID}`, "governance")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("原验收登记")));
  assert.ok(screen.getByText("建设场景核查条件"));
  assert.ok(screen.getByText("登记验收记录"));
  assert.ok(screen.getByRole("button", { name: "保存核查记录" }));
  assert.ok(calls.some((call) => call.path === `/api/v1/acceptances/${ID}/items`));
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { BusinessEffectPage } from "../../apps/web/src/features/adoption/BusinessEffectPage";
import {
  adoptionView,
  installFetch,
  page,
  props,
  renderPage,
  taskRecord,
} from "./adoption-harness.tsx";

test("H03 读取业务成效记录并渲染明细", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/adoption?")) {
      return { body: page([adoptionView()], 1) };
    }
    if (call.path.includes("/tasks")) {
      return { body: page([taskRecord()], 1) };
    }
    return undefined;
  });
  await renderPage(
    <BusinessEffectPage {...props("business=BIZ-202611-0001&metric=eligible")} />,
    "/H03",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("BIZ-202611-0001"));
  });
  assert.ok(screen.getByText("原样采用"));
  assert.ok(screen.getByText("统计周期"));
  const taskCall = calls.find((call) => call.path.includes("/tasks"));
  assert.ok(taskCall);
  assert.ok(taskCall.path.includes("search=BIZ-202611-0001"));
});

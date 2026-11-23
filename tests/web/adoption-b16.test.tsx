import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { AdoptionRecordsPage } from "../../apps/web/src/features/adoption/AdoptionRecordsPage";
import {
  adoptionView,
  installFetch,
  page,
  props,
  renderPage,
  taskRecord,
} from "./adoption-harness.tsx";

test("B16 读取 AI 参与任务明细并渲染业务编号", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/adoption?")) {
      return { body: page([adoptionView()], 1) };
    }
    if (call.path.includes("/tasks")) {
      return { body: page([taskRecord()], 1) };
    }
    return undefined;
  });
  await renderPage(<AdoptionRecordsPage {...props()} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("BIZ-202611-0001"));
  });
  const taskCall = calls.find((call) => call.path.includes("/tasks"));
  assert.ok(taskCall);
  assert.ok(taskCall.path.includes("entered_ai=true"));
  assert.ok(screen.getByText("原样采用"));
});

test("B16 无记录显示空状态", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/adoption?")) {
      return { body: page([adoptionView()], 1) };
    }
    if (call.path.includes("/tasks")) {
      return { body: page([], 0) };
    }
    return undefined;
  });
  await renderPage(<AdoptionRecordsPage {...props()} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("没有找到相关记录"));
  });
});

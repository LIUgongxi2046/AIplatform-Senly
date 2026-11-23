import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SemanticsDirectoryPage } from "../../apps/web/src/features/semantics/SemanticsDirectoryPage";
import {
  directoryItem,
  directoryPage,
  installFetch,
  props,
  renderPage,
} from "./semantics-harness.tsx";

test("N07 读取指标与对象目录", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/semantics/directory?")) {
      return { body: directoryPage([directoryItem()], 1) };
    }
    return undefined;
  });
  await renderPage(<SemanticsDirectoryPage {...props()} />, "/N07");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "指标与对象目录" })),
  );
  assert.ok(
    calls.some((call) => call.path.startsWith("/api/v1/semantics/directory?limit=8")),
  );
  assert.ok(screen.getByText("净销售额"));
  assert.ok(screen.getByText("net_sales"));
  assert.ok(screen.getByText("元"));
  assert.ok(screen.getByText("v1.6"));
});

test("N07 无记录时显示空状态", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/semantics/directory?")) {
      return { body: directoryPage([], 0) };
    }
    return undefined;
  });
  await renderPage(<SemanticsDirectoryPage {...props()} />, "/N07");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("没有找到相关定义")));
});

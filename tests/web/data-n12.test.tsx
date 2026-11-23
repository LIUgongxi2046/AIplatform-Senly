import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { LineagePage } from "../../apps/web/src/features/data/LineagePage";
import {
  installFetch,
  lineageView,
  props,
  renderPage,
} from "./data-harness.tsx";

test("N12 读取依赖关系画布数据", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/data/lineage") {
      return { body: lineageView() };
    }
    return undefined;
  });
  await renderPage(<LineagePage {...props("")} />, "/N12");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("依赖关系")));
  assert.ok(screen.getAllByText("门店库存明细").length > 0);
  assert.ok(screen.getAllByText("门店对象").length > 0);
  assert.ok(
    calls.some((call) => call.path === "/api/v1/data/lineage"),
  );
});

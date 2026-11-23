import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SourceDependencyPage } from "../../apps/web/src/features/data/SourceDependencyPage";
import {
  installFetch,
  props,
  renderPage,
  sourceDependencyView,
} from "./data-harness.tsx";

test("N06 读取来源与依赖", async () => {
  const calls = installFetch((call) => {
    if (
      call.method === "GET" &&
      call.path === "/api/v1/data/sources/SRC-INV/dependencies"
    ) {
      return { body: sourceDependencyView() };
    }
    return undefined;
  });
  await renderPage(<SourceDependencyPage {...props("source=SRC-INV")} />, "/N06");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("来源与依赖")));
  assert.ok(screen.getByText("门店库存明细"));
  assert.ok(screen.getByText("门店对象"));
  assert.ok(
    calls.some(
      (call) => call.path === "/api/v1/data/sources/SRC-INV/dependencies",
    ),
  );
});

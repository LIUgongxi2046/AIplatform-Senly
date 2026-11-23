import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { DependencyImpactPage } from "../../apps/web/src/features/ontology/DependencyImpactPage";
import {
  impactView,
  installFetch,
  objectPage,
  objectView,
  props,
  renderPage,
} from "./group9-harness.tsx";

test("N14 读取依赖影响并显示来源与影响范围", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/objects?")) {
      return { body: objectPage([objectView()]) };
    }
    if (call.path.includes("/impact")) {
      return { body: impactView() };
    }
    return undefined;
  });
  await renderPage(
    <DependencyImpactPage {...props("definition=OBJ-STORE", "developer")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("来源与定义")));
  assert.ok(screen.getByText("影响范围"));
  assert.ok(screen.getAllByText("字段向后兼容").length >= 1);
  assert.ok(calls.some((call) => call.path.includes("/impact")));
});

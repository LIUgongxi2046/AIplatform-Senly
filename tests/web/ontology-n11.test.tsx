import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ImpactCheckPage } from "../../apps/web/src/features/ontology/ImpactCheckPage";
import {
  installFetch,
  objectPage,
  objectView,
  props,
  renderPage,
} from "./group9-harness.tsx";

test("N11 显示原始记录并提交版本", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/objects?")) {
      return { body: objectPage([objectView({ status: "Ready", status_label: "已就绪", validation_state: "PASSED", validation_label: "验证通过" })]) };
    }
    return undefined;
  });
  await renderPage(
    <ImpactCheckPage {...props("definition=OBJ-STORE", "developer")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("原始记录")));
  assert.ok(screen.getByText("发布决定"));
  assert.ok(screen.getByRole("button", { name: "提交版本" }));
  assert.ok(calls.some((call) => call.path.startsWith("/api/v1/objects?")));
});

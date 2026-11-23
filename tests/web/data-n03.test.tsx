import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { QualityRulePage } from "../../apps/web/src/features/data/QualityRulePage";
import {
  installFetch,
  props,
  qualityRuleView,
  renderPage,
  sourceView,
} from "./data-harness.tsx";

test("N03 读取质量规则并保存", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/data/sources/SRC-INV") {
      return { body: sourceView() };
    }
    if (
      call.method === "GET" &&
      call.path === "/api/v1/data/sources/SRC-INV/quality-rule"
    ) {
      return { body: qualityRuleView() };
    }
    if (
      call.method === "POST" &&
      call.path === "/api/v1/data/sources/SRC-INV/quality-rule"
    ) {
      return { body: qualityRuleView({ maximum_age_seconds: 300, maximum_age_label: "5 分钟" }) };
    }
    return undefined;
  });
  await renderPage(<QualityRulePage {...props("source=SRC-INV")} />, "/N03");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("更新与质量规则")));
  assert.ok(screen.getByDisplayValue("snapshot_at"));
  fireEvent.click(screen.getByRole("button", { name: "保存规则" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" &&
          call.path === "/api/v1/data/sources/SRC-INV/quality-rule",
      ),
    ),
  );
});

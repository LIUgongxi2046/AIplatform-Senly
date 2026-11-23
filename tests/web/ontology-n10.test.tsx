import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { RulePage } from "../../apps/web/src/features/ontology/RulePage";
import {
  installFetch,
  props,
  renderPage,
  rulePage,
  ruleView,
} from "./group9-harness.tsx";

test("N10 读取规则目录并显示规则候选与保存规则候选", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/rules")) {
      return { body: rulePage([ruleView()]) };
    }
    return undefined;
  });
  await renderPage(<RulePage {...props("definition=OBJ-STORE", "developer")} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("规则候选")));
  assert.ok(calls.some((call) => call.path.startsWith("/api/v1/rules?")));
  assert.ok(screen.getAllByText("门店归属组织，营业状态按有效期管理").length >= 1);
  assert.ok(screen.getByRole("button", { name: "保存规则候选" }));
});

test("N10 空规则时显示当前范围没有记录", async () => {
  installFetch(() => ({ body: rulePage([]) }));
  await renderPage(<RulePage {...props("definition=OBJ-STORE", "developer")} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前范围没有记录")));
});

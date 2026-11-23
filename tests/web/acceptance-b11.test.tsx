import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { AcceptanceDirectoryPage } from "../../apps/web/src/features/acceptance/AcceptanceDirectoryPage";
import {
  acceptancePage,
  acceptanceView,
  installFetch,
  props,
  renderPage,
} from "./group9-harness.tsx";

test("B11 读取独立验收目录并显示验收记录", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/acceptances")) {
      return { body: acceptancePage([acceptanceView()]) };
    }
    return undefined;
  });
  await renderPage(
    <AcceptanceDirectoryPage {...props("", "governance")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("门店经营日报验收")));
  assert.ok(calls.some((call) => call.path.startsWith("/api/v1/acceptances?")));
  assert.ok(screen.getByText("广东 128 家门店"));
  assert.ok(screen.getByRole("link", { name: "查看记录" }));
});

test("B11 空目录显示没有找到相关记录", async () => {
  installFetch(() => ({ body: acceptancePage([]) }));
  await renderPage(
    <AcceptanceDirectoryPage {...props("", "governance")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("没有找到相关记录")));
});

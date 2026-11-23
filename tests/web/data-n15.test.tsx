import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { AppDatabasePage } from "../../apps/web/src/features/data/AppDatabasePage";
import {
  appTablePage,
  appTableView,
  installFetch,
  props,
  renderPage,
} from "./data-harness.tsx";

test("N15 读取应用数据库数据表", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/data/tables") {
      return { body: appTablePage([appTableView()]) };
    }
    return undefined;
  });
  await renderPage(<AppDatabasePage {...props("")} />, "/N15");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("门店日报")));
  assert.ok(screen.getByRole("heading", { name: "应用数据库", level: 1 }));
  assert.ok(
    calls.some((call) => call.path === "/api/v1/data/tables"),
  );
});

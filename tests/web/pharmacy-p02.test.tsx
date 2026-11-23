import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { PharmacyQueryPage } from "../../apps/web/src/features/pharmacy/PharmacyQueryPage";
import {
  installFetch,
  props,
  queryResult,
  renderPage,
} from "./pharmacy-harness.tsx";

test("P02 提交查询并显示检索结果", async () => {
  const calls = installFetch((call) => {
    if (call.method === "POST" && call.path === "/api/v1/pharmacy/queries") {
      return { body: queryResult() };
    }
    return undefined;
  });
  await renderPage(<PharmacyQueryPage {...props()} />, "/P02");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "药师资料查询" })),
  );
  fireEvent.click(screen.getByRole("button", { name: "查询资料" }));
  await waitFor(() =>
    assert.ok(
      calls.some((call) => call.method === "POST" && call.path === "/api/v1/pharmacy/queries"),
    ),
  );
  await waitFor(() => assert.ok(screen.getByText("DOC-v6.1")));
  assert.ok(screen.getAllByText("商品说明书审核资料").length > 0);
  assert.ok(screen.getAllByText("商品资料库").length > 0);
});

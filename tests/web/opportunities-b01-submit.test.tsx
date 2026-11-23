import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { RequestsPage } from "../../apps/web/src/features/opportunities/RequestsPage";
import {
  installFetch,
  page,
  props,
  renderPage,
  requestView,
} from "./opportunities-harness.tsx";

test("B01 提供提交需求入口与当前范围搜索", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/requests/summary")) {
      return {
        body: {
          counts: { Evaluating: 1 },
          total: 1,
          as_of: "2026-11-07T03:00:00Z",
        },
      };
    }
    return { body: page([requestView({ status: "Evaluating" })], 1) };
  });
  await renderPage(<RequestsPage {...props()} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("日报跨日退款核对"));
  });
  const submit = screen.getByRole("link", { name: "提交需求" });
  assert.equal(submit.getAttribute("href"), "/B02");
  assert.ok(screen.getByPlaceholderText("搜索当前范围的记录"));
});

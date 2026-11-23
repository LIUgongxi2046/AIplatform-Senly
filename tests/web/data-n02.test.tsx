import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ConnectionConfigPage } from "../../apps/web/src/features/data/ConnectionConfigPage";
import {
  installFetch,
  props,
  renderPage,
  sourceView,
} from "./data-harness.tsx";

test("N02 读取连接配置并验证连接", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/data/sources/SRC-INV") {
      return { body: sourceView() };
    }
    if (
      call.method === "POST" &&
      call.path === "/api/v1/data/sources/SRC-INV/validate"
    ) {
      return { body: sourceView({ validation_state: "PASSED" }) };
    }
    return undefined;
  });
  await renderPage(<ConnectionConfigPage {...props("source=SRC-INV")} />, "/N02");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "连接配置", level: 1 })),
  );
  assert.ok(screen.getByDisplayValue("门店库存明细"));
  fireEvent.click(screen.getByRole("button", { name: "验证连接" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" &&
          call.path === "/api/v1/data/sources/SRC-INV/validate",
      ),
    ),
  );
});

test("N02 缺少来源参数时显示空状态", async () => {
  installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/data/sources?")) {
      return { body: { items: [], next_cursor: null, total: 0, as_of: "2026-11-08T10:10:00Z" } };
    }
    return undefined;
  });
  await renderPage(<ConnectionConfigPage {...props("")} />, "/N02");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前范围没有记录")));
});

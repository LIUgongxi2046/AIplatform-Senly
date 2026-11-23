import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { LockShiftPage } from "../../apps/web/src/features/desktop/LockShiftPage";
import {
  desktopSessionView,
  installFetch,
  props,
  renderPage,
} from "./desktop-harness.tsx";

test("Y12 已认证会话显示终端与锁屏撤销操作", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/desktop/session") {
      return { body: desktopSessionView() };
    }
    if (
      call.method === "POST" &&
      call.path === "/api/v1/desktop/sessions/dddddddd-dddd-4ddd-8ddd-dddddddddddd/revoke"
    ) {
      return {
        body: desktopSessionView({
          state: "Revoked",
          state_label: "已撤销",
          version: "2",
          revoke_reason: "锁屏并撤销本地授权",
        }),
      };
    }
    return undefined;
  });
  await renderPage(<LockShiftPage {...props()} />, "/Y12");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("锁屏与换班")));
  assert.ok(screen.getByText("已认证"));
  assert.ok(screen.getByRole("button", { name: "锁屏并撤销本地授权" }));
  fireEvent.click(screen.getByRole("button", { name: "锁屏并撤销本地授权" }));
  await waitFor(() =>
    assert.ok(calls.some((call) => call.method === "POST")),
  );
  const write = calls.find((call) => call.method === "POST");
  assert.equal(
    write?.path,
    "/api/v1/desktop/sessions/dddddddd-dddd-4ddd-8ddd-dddddddddddd/revoke",
  );
  assert.equal((write?.body as Record<string, unknown>).expected_version, "1");
});

test("Y12 已撤销会话显示锁定状态与重新认证入口", async () => {
  installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/desktop/session") {
      return {
        body: desktopSessionView({ state: "Revoked", state_label: "已撤销" }),
      };
    }
    return undefined;
  });
  await renderPage(<LockShiftPage {...props()} />, "/Y12");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("会话已锁定")));
  assert.ok(screen.getByText("请完成企业认证后继续"));
  assert.ok(screen.getAllByText("已撤销").length >= 1);
  assert.ok(screen.getByRole("button", { name: "重新认证" }));
});

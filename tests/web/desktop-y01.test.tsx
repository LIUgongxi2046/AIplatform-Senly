import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { DesktopHomePage } from "../../apps/web/src/features/desktop/DesktopHomePage";
import {
  assistantSettingsView,
  clientReleasePage,
  installFetch,
  props,
  renderPage,
  session,
} from "./desktop-harness.tsx";

test("Y01 显示当前员工、三个入口与未采集状态", async () => {
  installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/session") {
      return { body: session() };
    }
    if (call.method === "GET" && call.path === "/api/v1/desktop/settings") {
      return { body: assistantSettingsView() };
    }
    return undefined;
  });
  await renderPage(<DesktopHomePage {...props()} />, "/Y01");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("你好，李晓晴")));
  assert.ok(screen.getByText("当前窗口指导"));
  assert.ok(screen.getByText("我的任务"));
  assert.ok(screen.getByText("动作计划"));
  assert.ok(screen.getByText(/当前未采集窗口内容/));
  assert.ok(screen.getByLabelText("助手问题"));
});

test("Y01 下载面板显示两个平台待发布状态", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/session") {
      return { body: session() };
    }
    if (call.method === "GET" && call.path === "/api/v1/desktop/settings") {
      return { body: assistantSettingsView() };
    }
    if (call.method === "GET" && call.path === "/api/v1/desktop/client-releases") {
      return { body: clientReleasePage() };
    }
    return undefined;
  });
  await renderPage(<DesktopHomePage {...props()} />, "/Y01");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("你好，李晓晴")));
  fireEvent.click(screen.getByRole("button", { name: "下载客户端" }));
  await waitFor(() => assert.ok(screen.getByText("Windows")));
  assert.ok(screen.getByText("macOS"));
  assert.equal(screen.getAllByText("待发布").length, 2);
  assert.ok(calls.some((call) => call.path === "/api/v1/desktop/client-releases"));
});

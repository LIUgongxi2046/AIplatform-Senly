import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { AssistantSettingsPage } from "../../apps/web/src/features/desktop/AssistantSettingsPage";
import {
  assistantSettingsView,
  installFetch,
  props,
  renderPage,
} from "./desktop-harness.tsx";

test("Y02 读取助手设置并展示字段", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/desktop/settings") {
      return { body: assistantSettingsView() };
    }
    return undefined;
  });
  await renderPage(<AssistantSettingsPage {...props()} />, "/Y02");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "助手设置", level: 2 })),
  );
  assert.ok(screen.getByText("唤起快捷键"));
  assert.ok(screen.getByText("静默时段"));
  assert.ok(screen.getByText("锁屏隐藏"));
  assert.equal(
    (screen.getByLabelText("唤起快捷键") as HTMLInputElement).value,
    "Ctrl + S + H",
  );
  assert.equal(calls[0]?.path, "/api/v1/desktop/settings");
});

test("Y02 保存设置提交到接口并携带修改值", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/desktop/settings") {
      return { body: assistantSettingsView() };
    }
    if (call.method === "POST" && call.path === "/api/v1/desktop/settings") {
      return {
        body: assistantSettingsView({
          shortcut_key: "Ctrl + Alt + H",
          tray_entry: false,
        }),
      };
    }
    return undefined;
  });
  await renderPage(<AssistantSettingsPage {...props()} />, "/Y02");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "助手设置", level: 2 })),
  );
  fireEvent.change(screen.getByLabelText("唤起快捷键"), {
    target: { value: "Ctrl + Alt + H" },
  });
  fireEvent.click(screen.getByRole("switch", { name: "托盘入口" }));
  fireEvent.click(screen.getByRole("button", { name: "保存设置" }));
  await waitFor(() =>
    assert.ok(calls.some((call) => call.method === "POST")),
  );
  const write = calls.find((call) => call.method === "POST");
  assert.equal(write?.path, "/api/v1/desktop/settings");
  const body = write?.body as Record<string, unknown>;
  assert.equal(body.shortcut_key, "Ctrl + Alt + H");
  assert.equal(body.tray_entry, false);
});

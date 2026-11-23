import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { VoiceTargetPage } from "../../apps/web/src/features/context/VoiceTargetPage";
import {
  contextTargetPage,
  deviceSession,
  installFetch,
  props,
  renderPage,
  voiceSessionPage,
} from "./context-harness.tsx";

test("Y20 展示语音目标表单并带入最近转写", async () => {
  installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/context/targets") {
      return { body: contextTargetPage() };
    }
    if (call.method === "GET" && call.path === "/api/v1/context/voice-sessions") {
      return { body: voiceSessionPage(1) };
    }
    if (call.method === "GET" && call.path === "/api/v1/desktop/session") {
      return { body: deviceSession() };
    }
    return undefined;
  });
  await renderPage(<VoiceTargetPage {...props()} />, "/Y20");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("语音与目标确认")));
  assert.ok(screen.getByText("识别文字 / 工作目标"));
  assert.ok(screen.getByText("目标窗口"));
  assert.ok(screen.getByText("药品 / 商品"));
  fireEvent.click(screen.getByRole("button", { name: "带入最近转写" }));
  await waitFor(() =>
    assert.equal(
      (screen.getByLabelText("识别文字 / 工作目标") as HTMLTextAreaElement).value,
      "体育西店补货维生素C片五十六盒",
    ),
  );
});

test("Y20 保存草稿并确认范围创建 ContextDraft", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/context/targets") {
      return { body: contextTargetPage() };
    }
    if (call.method === "GET" && call.path === "/api/v1/context/voice-sessions") {
      return { body: voiceSessionPage(0) };
    }
    if (call.method === "GET" && call.path === "/api/v1/desktop/session") {
      return { body: deviceSession() };
    }
    if (call.method === "POST" && call.path === "/api/v1/context/drafts") {
      return {
        body: {
          draft_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
          grant_id: "ffffffff-ffff-4fff-8fff-ffffffffffff",
          grant_version: "1",
          target_ref: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
          purpose: "核对补货参数并保存申请草稿",
          transcript: "核对补货参数并保存申请草稿",
          key_fields: {},
          verified: true,
          created_at: "2026-11-17T02:00:00Z",
        },
      };
    }
    return undefined;
  });
  await renderPage(<VoiceTargetPage {...props()} />, "/Y20");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("语音与目标确认")));
  fireEvent.change(screen.getByLabelText("识别文字 / 工作目标"), {
    target: { value: "核对补货参数并保存申请草稿" },
  });
  fireEvent.change(screen.getByLabelText("目标窗口"), {
    target: { value: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" },
  });
  fireEvent.click(
    screen.getByRole("checkbox", { name: /我已核对目标窗口与本次用途/ }),
  );
  fireEvent.click(screen.getByRole("button", { name: "保存草稿并确认范围" }));
  await waitFor(() =>
    assert.ok(calls.some((call) => call.method === "POST")),
  );
  const write = calls.find((call) => call.method === "POST");
  assert.equal(write?.path, "/api/v1/context/drafts");
  const body = write?.body as Record<string, unknown>;
  assert.equal(body.verified, true);
  assert.equal(body.transcript, "核对补货参数并保存申请草稿");
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { TermsPage } from "../../apps/web/src/features/context/TermsPage";
import {
  installFetch,
  props,
  renderPage,
  termsDocumentView,
} from "./context-harness.tsx";

test("L05 读取服务条款并显示待发布正文与版本", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/context/terms") {
      return { body: termsDocumentView() };
    }
    return undefined;
  });
  await renderPage(<TermsPage {...props()} />, "/L05");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(
      screen.getByRole("heading", { name: "服务条款与隐私说明", level: 1 }),
    ),
  );
  assert.ok(screen.getByText(/待企业提供/));
  assert.equal(
    screen.getByText("版本", { selector: "dt" }).nextElementSibling?.textContent,
    "待发布",
  );
  assert.equal(calls[0]?.path, "/api/v1/context/terms");
});

test("L05 无权限显示拒绝状态", async () => {
  installFetch(() => ({
    status: 403,
    body: {
      code: "CONTEXT_SCOPE_DENIED",
      request_id: "12121212-1212-4212-8212-121212121212",
      message: "当前请求超出授权动作",
      retryable: false,
      recovery_action: "REAUTHENTICATE",
      related_refs: [],
    },
  }));
  await renderPage(<TermsPage {...props()} />, "/L05");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前没有访问权限")));
});

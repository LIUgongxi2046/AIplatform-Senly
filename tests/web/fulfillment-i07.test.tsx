import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SubmissionPage } from "../../apps/web/src/features/fulfillment/SubmissionPage";
import {
  errorEnvelope,
  installFetch,
  preparedSubmissionView,
  props,
  renderPage,
  submissionView,
} from "./fulfillment-harness.tsx";

test("I07 读取提交前核验并提交业务单据", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/fulfillment/submissions?")) {
      return { body: preparedSubmissionView() };
    }
    if (call.method === "POST" && call.path === "/api/v1/fulfillment/submissions") {
      return { body: submissionView(), status: 201 };
    }
    return undefined;
  });
  await renderPage(<SubmissionPage {...props("case=INV-0248")} />, "/I07");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "业务单据提交" })));
  assert.ok(
    calls.some((call) =>
      call.path.startsWith("/api/v1/fulfillment/submissions?case_number=INV-0248"),
    ),
  );
  assert.ok(screen.getByText("提交前核验"));
  assert.ok(screen.getAllByText("维生素C片").length > 0);
  const approvalLinks = screen
    .getAllByRole("link")
    .filter((link) => (link.getAttribute("href") ?? "").includes("/I06"));
  assert.ok(approvalLinks.length >= 2);
  for (const link of approvalLinks) {
    assert.match(
      link.getAttribute("href") ?? "",
      /approval=68000000-0000-4000-8000-000000000248/,
    );
  }

  fireEvent.change(
    screen.getByPlaceholderText("填写核对结果、审批依据或需要说明的事项"),
    { target: { value: "核对审批参数、当前库存与权限后提交" } },
  );
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "确认提交" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" && call.path === "/api/v1/fulfillment/submissions",
      ),
    ),
  );
});

test("I07 结果未知时仅提供原请求查询入口", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/submissions?")) {
      return {
        body: preparedSubmissionView({
          state: "Unknown",
          state_label: "结果未知",
          can_submit: false,
        }),
      };
    }
    return undefined;
  });
  await renderPage(<SubmissionPage {...props("case=INV-0248")} />, "/I07");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText("写入结果未知，仅按原请求查询，不重新发起提交。")),
  );
  assert.ok(screen.getByRole("link", { name: "查询原请求回执" }));
});

test("I07 无权限读取时显示可恢复拒绝状态", async () => {
  installFetch(() => ({
    status: 403,
    body: errorEnvelope("FULFILLMENT_SCOPE_DENIED", "当前请求超出授权动作"),
  }));
  await renderPage(<SubmissionPage {...props("case=INV-0248")} />, "/I07");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前没有访问权限")));
});

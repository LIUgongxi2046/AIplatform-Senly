import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ApprovalDetailPage } from "../../apps/web/src/features/operations/ApprovalDetailPage";
import {
  APPROVAL_ID,
  CASE_ID,
  approvalView,
  errorEnvelope,
  installFetch,
  props,
  renderPage,
} from "./operations-harness.tsx";

const SEARCH = `approval=${APPROVAL_ID}&case=${CASE_ID}`;

test("I06 读取原审批决定、参数与有效期并进入时效核查", async () => {
  const calls = installFetch(() => ({
    body: approvalView({
      title: "广州天河体育西店 维生素C片 紧急补货",
      status: "Approved",
      status_label: "已批准",
      decision: "approve",
      decision_reason: "补足安全库存",
      decided_at: "2026-11-07T10:40:00Z",
      decided_by: "22222222-2222-4222-8222-222222222222",
      decided_name: "SIMULATED管理",
      authority_ref: "AUTH-1107-0248",
      approved_quantity: "56",
      can_decide: false,
      can_cancel: false,
      can_resubmit: false,
      timeliness: "Valid",
      timeliness_label: "当前审批有效",
    }),
  }));
  await renderPage(<ApprovalDetailPage {...props(SEARCH)} />, "/I06");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText("APP-1107-0248 · 审批详情")),
  );
  assert.match(calls[0]?.path ?? "", /^\/api\/v1\/inventory\/approvals\//);
  assert.ok(screen.getByText("广州天河体育西店 维生素C片 紧急补货"));
  assert.ok(screen.getByText("同意"));
  assert.ok(screen.getByText("56 盒"));
  assert.ok(screen.getByText("¥672.00"));
  assert.ok(screen.getByText("AUTH-1107-0248"));
  assert.ok(screen.getByText("当前审批有效"));
  const verify = screen.getAllByRole("link", { name: "核验执行条件" })[0];
  assert.match(verify?.getAttribute("href") ?? "", /^\/L11\?approval=/);
});

test("I06 待审批状态保留等待与核验入口", async () => {
  installFetch(() => ({ body: approvalView() }));
  await renderPage(<ApprovalDetailPage {...props(SEARCH)} />, "/I06");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("待审批")));
  assert.ok(screen.getByText("等待原审批岗位决定"));
  assert.ok(screen.getByText("尚未批准"));
});

test("I06 无权限读取显示拒绝状态", async () => {
  installFetch(() => ({
    status: 403,
    body: errorEnvelope("OPERATIONS_SCOPE_DENIED", "当前请求超出授权动作"),
  }));
  await renderPage(<ApprovalDetailPage {...props(SEARCH)} />, "/I06");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前没有访问权限")));
});

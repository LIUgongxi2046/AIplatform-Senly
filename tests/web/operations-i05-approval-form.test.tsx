import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ApprovalFormPage } from "../../apps/web/src/features/operations/ApprovalFormPage";
import {
  CASE_ID,
  MANAGER,
  RECOMMENDATION_ID,
  approvalView,
  installFetch,
  inventoryView,
  props,
  recommendationView,
  renderPage,
} from "./operations-harness.tsx";

const SEARCH = `recommendation=${RECOMMENDATION_ID}&case=${CASE_ID}`;

test("I05 提交已确认建议与原审批参数", async () => {
  const calls = installFetch((call) => {
    if (call.path === "/api/v1/inventory/approvals") {
      return { status: 201, body: approvalView() };
    }
    if (call.path.endsWith("/approvers")) {
      return {
        body: [
          {
            approver_id: MANAGER,
            approver_name: "SIMULATED管理",
            position: "供应链审批岗位",
          },
        ],
      };
    }
    if (call.path.startsWith("/api/v1/inventory/recommendations/")) {
      return {
        body: recommendationView({
          status: "Confirmed",
          status_label: "已确认",
          confirmed_name: "SIMULATED员工",
          can_confirm: false,
          can_apply: true,
        }),
      };
    }
    return { body: inventoryView() };
  });
  await renderPage(<ApprovalFormPage {...props(SEARCH)} />, "/I05");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("button", { name: "提交当前版本复核" })),
  );
  assert.ok(screen.getByText("¥672.00"));
  assert.ok(screen.getByText("ERP 门店补货审批"));
  assert.ok(screen.getByLabelText("审批人"));
  fireEvent.change(screen.getByLabelText("申请名称"), {
    target: { value: "广州天河体育西店 维生素C片 紧急补货" },
  });
  fireEvent.click(screen.getByRole("button", { name: "提交当前版本复核" }));
  await waitFor(() =>
    assert.ok(calls.some((call) => call.path === "/api/v1/inventory/approvals")),
  );
  const create = calls.find((call) => call.path === "/api/v1/inventory/approvals");
  const body = create?.body as Record<string, unknown>;
  assert.equal(body.recommendation_id, RECOMMENDATION_ID);
  assert.equal(body.recommendation_version, "1");
  assert.equal(body.approver_id, MANAGER);
  assert.equal(body.approver_name, "SIMULATED管理");
  assert.equal(body.title, "广州天河体育西店 维生素C片 紧急补货");
  assert.equal(body.original_flow, "ERP 门店补货审批");
  assert.match(String(body.valid_until), /T23:59:59Z$/);
});

test("I05 未确认建议不展示提交表单", async () => {
  installFetch((call) => {
    if (call.path.endsWith("/approvers"))
      return {
        body: [
          {
            approver_id: MANAGER,
            approver_name: "SIMULATED管理",
            position: "供应链审批岗位",
          },
        ],
      };
    if (call.path.startsWith("/api/v1/inventory/recommendations/"))
      return { body: recommendationView() };
    return { body: inventoryView() };
  });
  await renderPage(<ApprovalFormPage {...props(SEARCH)} />, "/I05");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText("处置建议尚未确认，不能提交审批。")),
  );
  assert.equal(document.querySelector("#business-form"), null);
  assert.match(
    screen
      .getByRole("link", { name: "返回确认处置建议" })
      .getAttribute("href") ?? "",
    new RegExp(`^/I04\\?recommendation=${RECOMMENDATION_ID}`),
  );
});

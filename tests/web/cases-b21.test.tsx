import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { HrApplicationPage } from "../../apps/web/src/features/cases/HrApplicationPage";
import {
  context,
  environmentId,
  makeApi,
  organizationId,
  principalId,
  renderCasesPage,
} from "./cases-harness";

const session = {
  principal: {
    principal_id: principalId,
    kind: "EMPLOYEE",
    display_name: "李晓晴",
    status: "ACTIVE",
  },
  memberships: [
    {
      organization_id: organizationId,
      valid_from: "2026-01-01T00:00:00Z",
      valid_until: null,
    },
  ],
  capabilities: [
    {
      environment_id: environmentId,
      organization_id: organizationId,
      resource_id: principalId,
      action: "read",
      purpose: "SIMULATED-FR30",
    },
  ],
  policy_version: "1",
  current_scope: null,
};

test("B21 人事服务申请显示本人身份、制度和材料范围", async (t) => {
  const api = makeApi();
  const view = await renderCasesPage(
    <HrApplicationPage
      context={context}
      api={api}
      params={new URLSearchParams()}
      workbench="employee"
    />,
    (url) => {
      if (url.pathname === "/api/v1/session") return session;
      throw new Error("未登记的测试请求 " + url.pathname);
    },
    "/B21",
  );
  t.after(view.close);
  assert.ok(await view.screen.findByText("提交原人事流程"));
  assert.ok(view.screen.getByLabelText("申请类型"));
  assert.ok(view.screen.getByLabelText("材料范围"));
  assert.ok(view.screen.getAllByText("在职证明 · 李晓晴").length > 0);
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { RequestProgressPage } from "../../apps/web/src/features/opportunities/RequestProgressPage";
import {
  installFetch,
  props,
  renderPage,
  requestView,
} from "./opportunities-harness.tsx";

const REQUEST = "44444444-4444-4444-8444-444444444444";

test("B27 读取指定需求并保留目标、验收与处理记录", async (t) => {
  const calls = installFetch(() => ({ body: requestView() }));
  await renderPage(
    <RequestProgressPage {...props(`request=${REQUEST}`, "employee")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("日报跨日退款核对")));
  assert.equal(
    calls[0]?.path,
    `/api/v1/opportunities/requests/${REQUEST}?scope=mine`,
  );
  assert.ok(screen.getByText("核对营业日与退款入账日。"));
  assert.ok(screen.getByText("跨日退款 18 条。"));
  assert.ok(screen.getByText("提交需求"));
  assert.equal(
    screen.getByRole("link", { name: "开始验收" }).getAttribute("href"),
    `/B26?request=${REQUEST}`,
  );
});

test("B27 可补充状态提供补充材料入口", async (t) => {
  installFetch(() => ({
    body: requestView({
      status: "Draft",
      status_label: "草稿",
      can_supplement: true,
      can_accept: false,
    }),
  }));
  await renderPage(
    <RequestProgressPage {...props(`request=${REQUEST}`, "employee")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.equal(
      screen.getByRole("link", { name: "补充需求材料" }).getAttribute("href"),
      `/B02?request=${REQUEST}`,
    );
  });
  assert.equal(screen.queryByRole("link", { name: "开始验收" }), null);
});

test("B27 需求不存在时显示原错误", async (t) => {
  installFetch(() => ({
    status: 404,
    body: {
      code: "SERVICE_REQUEST_UNAVAILABLE",
      request_id: "12121212-1212-4212-8212-121212121212",
      message: "当前范围没有对应需求",
      retryable: false,
      recovery_action: "READ_CURRENT",
      related_refs: [],
    },
  }));
  await renderPage(
    <RequestProgressPage {...props(`request=${REQUEST}`, "employee")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前范围没有对应需求")));
});

test("B27 有材料版本时显示材料版本栏目", async (t) => {
  installFetch(() => ({
    body: requestView({
      versions: [
        {
          revision: "1",
          status: "Evaluating",
          status_label: "评估中",
          goal: "核对营业日与退款入账日。",
          acceptance: "跨日退款 18 条。",
          attachments: ["业务流程与异常清单-v1.1.xlsx"],
          created_at: "2026-11-07T02:00:00Z",
          created_by: "11111111-1111-4111-8111-111111111111",
        },
        {
          revision: "2",
          status: "Evaluating",
          status_label: "评估中",
          goal: "区分订单、包裹与待回执状态。",
          acceptance: "已补充 5 份样例。",
          attachments: ["验收样例说明-v1.0.md"],
          created_at: "2026-11-08T02:00:00Z",
          created_by: "11111111-1111-4111-8111-111111111111",
        },
      ],
    }),
  }));
  await renderPage(
    <RequestProgressPage {...props(`request=${REQUEST}`, "employee")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("材料版本")));
  assert.ok(screen.getByText("r1"));
  assert.ok(screen.getByText("r2"));
  assert.ok(screen.getByText("区分订单、包裹与待回执状态。"));
});

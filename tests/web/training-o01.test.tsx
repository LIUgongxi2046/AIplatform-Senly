import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { StoreCourseListPage } from "../../apps/web/src/features/training/CourseListPage";
import {
  coursePage,
  errorEnvelope,
  installFetch,
  props,
  renderPage,
} from "./training-harness.tsx";

test("O01 门店运营列出课程目录并请求课程接口", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/training/courses")) {
      return { body: coursePage() };
    }
    return undefined;
  });
  await renderPage(<StoreCourseListPage {...props()} />, "/O01");
  const { screen, within } = await import("@testing-library/react");
  const first = await screen.findByRole("row", { name: /门店开闭店操作/ });
  assert.equal(calls[0]?.method, "GET");
  assert.ok(calls[0]?.path.startsWith("/api/v1/training/courses"));
  assert.ok(calls[0]?.path.includes("limit=8"));
  const second = screen.getByRole("row", { name: /商品陈列规范/ });
  assert.equal(within(first).getAllByRole("cell", { name: "未开始" }).length, 2);
  assert.ok(within(second).getByRole("cell", { name: "40%" }));
  assert.ok(within(second).getByRole("cell", { name: "学习中" }));
});

test("O01 无权限时显示拒绝状态", async () => {
  installFetch(() => ({
    status: 403,
    body: errorEnvelope("TRAINING_SCOPE_DENIED", "当前主体没有该动作授权"),
  }));
  await renderPage(<StoreCourseListPage {...props()} />, "/O01");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前没有访问权限")));
  assert.ok(screen.getByText("当前主体没有该动作授权"));
});

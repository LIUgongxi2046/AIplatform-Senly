import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { PositionCourseListPage } from "../../apps/web/src/features/training/CourseListPage";
import {
  coursePage,
  installFetch,
  props,
  renderPage,
} from "./training-harness.tsx";

test("O02 岗位课程按岗位筛选并请求课程接口", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/training/courses")) {
      return { body: coursePage() };
    }
    return undefined;
  });
  await renderPage(
    <PositionCourseListPage {...props("position=门店运营")} />,
    "/O02",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getAllByText("门店开闭店操作")));
  assert.ok(calls[0]?.path.includes("position=%E9%97%A8%E5%BA%97%E8%BF%90%E8%90%A5"));
  assert.ok(screen.getAllByText("岗位课程").length > 0);
});

test("O02 无记录时显示空白状态", async () => {
  installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/training/courses")) {
      return { body: coursePage({ items: [], total: 0 }) };
    }
    return undefined;
  });
  await renderPage(
    <PositionCourseListPage {...props("position=供应链")} />,
    "/O02",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("没有找到相关记录")));
});

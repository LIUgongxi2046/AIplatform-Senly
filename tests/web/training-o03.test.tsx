import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { CourseLearningPage } from "../../apps/web/src/features/training/CourseLearningPage";
import {
  COURSE_ID,
  courseView,
  errorEnvelope,
  installFetch,
  props,
  renderPage,
} from "./training-harness.tsx";

test("O03 课程学习展示章节与学习进度", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === `/api/v1/training/courses/${COURSE_ID}`) {
      return { body: courseView() };
    }
    return undefined;
  });
  await renderPage(
    <CourseLearningPage {...props(`course=${COURSE_ID}`)} />,
    "/O03",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: /开店与闭店操作/ })),
  );
  assert.equal(calls[0]?.path, `/api/v1/training/courses/${COURSE_ID}`);
  assert.ok(screen.getByRole("heading", { name: /营业数据核对/ }));
  assert.ok(screen.getByText("50%"));
  assert.ok(screen.getByText("v2.1"));
});

test("O03 缺少课程编号时显示错误", async () => {
  installFetch(() => undefined);
  await renderPage(<CourseLearningPage {...props()} />, "/O03");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText(/缺少课程编号/)));
});

test("O03 无权限显示拒绝状态", async () => {
  installFetch(() => ({
    status: 403,
    body: errorEnvelope("COURSE_POSITION_DENIED", "当前岗位没有该课程的授权"),
  }));
  await renderPage(
    <CourseLearningPage {...props(`course=${COURSE_ID}`)} />,
    "/O03",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前没有访问权限")));
  assert.ok(screen.getByText("当前岗位没有该课程的授权"));
});

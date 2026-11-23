import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ExamResultPage } from "../../apps/web/src/features/training/ExamResultPage";
import {
  ATTEMPT_ID,
  attemptView,
  errorEnvelope,
  installFetch,
  props,
  renderPage,
} from "./training-harness.tsx";

test("O05 考核结果展示成绩与评分依据", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === `/api/v1/training/attempts/${ATTEMPT_ID}`) {
      return { body: attemptView() };
    }
    return undefined;
  });
  await renderPage(
    <ExamResultPage {...props(`attempt=${ATTEMPT_ID}`)} />,
    "/O05",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "考核结果", level: 1 })),
  );
  assert.equal(calls[0]?.path, `/api/v1/training/attempts/${ATTEMPT_ID}`);
  assert.ok(screen.getByText("100 / 60"));
  assert.ok(screen.getByText("已通过"));
  assert.ok(screen.getByRole("heading", { name: "EXAM-00001", level: 2 }));
  assert.ok(screen.getByText("正确答案：营业数据核对"));
});

test("O05 未通过答卷显示复训要求", async () => {
  installFetch((call) => {
    if (call.method === "GET" && call.path === `/api/v1/training/attempts/${ATTEMPT_ID}`) {
      return {
        body: attemptView({
          score: 50,
          passed: false,
          state: "Retraining",
          state_label: "需复训",
          retraining_requirement: "成绩未达到通过线，需要重新学习课程后再次考核。",
        }),
      };
    }
    return undefined;
  });
  await renderPage(
    <ExamResultPage {...props(`attempt=${ATTEMPT_ID}`)} />,
    "/O05",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("未通过")));
  assert.ok(screen.getByText("成绩未达到通过线，需要重新学习课程后再次考核。"));
});

test("O05 无权限显示拒绝状态", async () => {
  installFetch(() => ({
    status: 403,
    body: errorEnvelope("TRAINING_SCOPE_DENIED", "当前主体没有该动作授权"),
  }));
  await renderPage(
    <ExamResultPage {...props(`attempt=${ATTEMPT_ID}`)} />,
    "/O05",
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前没有访问权限")));
});

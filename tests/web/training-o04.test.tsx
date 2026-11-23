import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ExamPage } from "../../apps/web/src/features/training/ExamPage";
import {
  COURSE_ID,
  attemptView,
  examView,
  installFetch,
  props,
  renderPage,
} from "./training-harness.tsx";

test("O04 岗位考核展示题目并可提交答卷", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === `/api/v1/training/courses/${COURSE_ID}/exam`) {
      return { body: examView() };
    }
    if (call.method === "POST" && call.path === `/api/v1/training/courses/${COURSE_ID}/attempts`) {
      return { status: 201, body: attemptView() };
    }
    return undefined;
  });
  await renderPage(<ExamPage {...props(`course=${COURSE_ID}`)} />, "/O04");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText(/闭店前必须完成的核对动作是/)));
  assert.equal(
    calls[0]?.path,
    `/api/v1/training/courses/${COURSE_ID}/exam`,
  );
  assert.ok(screen.getByRole("heading", { level: 2, name: /题库 v2\.1/ }));

  fireEvent.change(screen.getAllByRole("combobox")[0], {
    target: { value: "营业数据核对" },
  });
  fireEvent.change(screen.getAllByRole("combobox")[1], {
    target: { value: "门店负责人" },
  });
  fireEvent.click(screen.getByRole("button", { name: "提交答卷" }));
  await waitFor(() => assert.equal(calls.length, 2));
  const submitted = calls[1]?.body as Record<string, unknown>;
  assert.equal(submitted.question_bank_version, "v2.1");
  assert.deepEqual(submitted.answers, [
    { question_index: 0, answer: "营业数据核对" },
    { question_index: 1, answer: "门店负责人" },
  ]);
});

test("O04 未作答时阻止提交", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path === `/api/v1/training/courses/${COURSE_ID}/exam`) {
      return { body: examView() };
    }
    return undefined;
  });
  await renderPage(<ExamPage {...props(`course=${COURSE_ID}`)} />, "/O04");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText(/闭店前必须完成的核对动作是/)));
  fireEvent.click(screen.getByRole("button", { name: "提交答卷" }));
  assert.match((await screen.findByRole("alert")).textContent ?? "", /第 1 题尚未选择答案/);
  assert.equal(calls.length, 1);
  fireEvent.change(screen.getAllByRole("combobox")[0], {
    target: { value: "营业数据核对" },
  });
  fireEvent.click(screen.getByRole("button", { name: "提交答卷" }));
  assert.match((await screen.findByRole("alert")).textContent ?? "", /第 2 题尚未选择答案/);
  assert.equal(calls.length, 1);
});

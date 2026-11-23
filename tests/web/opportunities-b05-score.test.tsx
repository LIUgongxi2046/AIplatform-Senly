import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ScorePage } from "../../apps/web/src/features/opportunities/ScorePage";
import {
  historyEntry,
  installFetch,
  page,
  props,
  renderPage,
  sceneView,
  scoreView,
} from "./opportunities-harness.tsx";

const SCENE = "55555555-5555-4555-8555-555555555555";

function routes(call: { method: string; path: string }) {
  if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
    return { body: page([sceneView()], 1) };
  }
  if (call.path === `/api/v1/opportunities/scenes/${SCENE}`) {
    return { body: sceneView() };
  }
  if (call.path.includes("/scores")) {
    return { body: page([scoreView()], 1) };
  }
  if (call.path.includes("/history")) {
    return {
      body: { items: [historyEntry({ kind: "score", detail: "评分 92.00" })], as_of: "2026-11-07T03:00:00Z" },
    };
  }
  if (call.method === "POST") {
    return { status: 201, body: scoreView({ revision: "2" }) };
  }
  return undefined;
}

test("B05 读取当前评分并按If-Match保存四维加权评分", async (t) => {
  const calls = installFetch(routes);
  await renderPage(<ScorePage {...props(`scene=${SCENE}`, "governance")} />);
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("已准入")));
  assert.ok(screen.getAllByText("92.00").length > 0);
  fireEvent.change(screen.getByLabelText("业务价值（0–30）"), {
    target: { value: "30" },
  });
  fireEvent.change(screen.getByLabelText("数据条件（0–30）"), {
    target: { value: "25" },
  });
  fireEvent.change(screen.getByLabelText("使用频率（0–20）"), {
    target: { value: "20" },
  });
  fireEvent.change(screen.getByLabelText("交付条件（0–20）"), {
    target: { value: "20" },
  });
  fireEvent.change(screen.getByLabelText("处理依据与后续事项"), {
    target: { value: "业务任务与资料完整。" },
  });
  fireEvent.click(
    screen.getByLabelText("已核对当前对象、范围、材料版本与本次结论"),
  );
  fireEvent.click(screen.getByRole("button", { name: "保存核查记录" }));
  await waitFor(() => {
    assert.equal(calls.filter((call) => call.method === "POST").length, 1);
  });
  const created = calls.find((call) => call.method === "POST")!;
  assert.equal(
    created.path,
    `/api/v1/opportunities/scenes/${SCENE}/scores`,
  );
  assert.equal(created.headers["If-Match"], '"2"');
  assert.deepEqual(
    {
      value: (created.body as Record<string, unknown>).value_points,
      data: (created.body as Record<string, unknown>).data_points,
      frequency: (created.body as Record<string, unknown>).frequency_points,
      delivery: (created.body as Record<string, unknown>).delivery_points,
      verified: (created.body as Record<string, unknown>).verified,
    },
    { value: 30, data: 25, frequency: 20, delivery: 20, verified: true },
  );
});

test("B05 缺少评分或未核对时拒绝提交并保留原表单", async (t) => {
  const calls = installFetch(routes);
  await renderPage(<ScorePage {...props(`scene=${SCENE}`, "governance")} />);
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("已准入")));
  const form = screen
    .getByRole("button", { name: "保存核查记录" })
    .closest("form");
  assert.ok(form);
  fireEvent.submit(form);
  await waitFor(() => {
    assert.ok(screen.getByText("请填写 0–30、0–30、0–20、0–20 范围内的整数评分"));
  });
  assert.equal(calls.filter((call) => call.method === "POST").length, 0);
});

test("B05 只读角色不显示评分表单", async (t) => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
      return { body: page([sceneView({ can_manage: false })], 1) };
    }
    if (call.path === `/api/v1/opportunities/scenes/${SCENE}`) {
      return { body: sceneView({ can_manage: false }) };
    }
    if (call.path.includes("/scores")) return { body: page([], 0) };
    return { body: { items: [], as_of: "2026-11-07T03:00:00Z" } };
  });
  await renderPage(<ScorePage {...props(`scene=${SCENE}`, "employee")} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("当前岗位不能登记场景评分"));
  });
  assert.equal(screen.queryByRole("button", { name: "保存核查记录" }), null);
});

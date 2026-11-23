import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ReviewExitPage } from "../../apps/web/src/features/opportunities/ReviewExitPage";
import {
  exitView,
  historyEntry,
  installFetch,
  page,
  props,
  renderPage,
  reviewView,
  sceneView,
} from "./opportunities-harness.tsx";

const SCENE = "55555555-5555-4555-8555-555555555555";
const EXIT = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";

function routes(call: { method: string; path: string }) {
  if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
    return { body: page([sceneView()], 1) };
  }
  if (call.path === `/api/v1/opportunities/scenes/${SCENE}`) {
    return { body: sceneView() };
  }
  if (call.path.includes("/exits") && call.path.endsWith("/receipts")) {
    return { body: exitView({ status: "Completed", status_label: "退出完成" }) };
  }
  if (call.path.includes("/exits") && call.method === "POST") {
    return { status: 201, body: exitView({ exit_id: EXIT }) };
  }
  if (call.path.includes("/exits")) {
    return { body: page([exitView()], 1) };
  }
  if (call.path.includes("/reviews") && call.method === "POST") {
    return { status: 201, body: reviewView({ review_id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd" }) };
  }
  if (call.path.includes("/reviews")) {
    return { body: [reviewView()] };
  }
  if (call.path.includes("/history")) {
    return { body: { items: [historyEntry()], as_of: "2026-11-07T03:00:00Z" } };
  }
  return undefined;
}

test("B10 登记退出申请并记录FR11与FR30交接回执", async (t) => {
  const calls = installFetch(routes);
  await renderPage(<ReviewExitPage {...props(`scene=${SCENE}`, "governance")} />);
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("等待退出交接")));
  fireEvent.change(screen.getByLabelText("申请范围"), {
    target: { value: "广东 128 家门店" },
  });
  fireEvent.change(screen.getByLabelText("接收人编号"), {
    target: { value: "22222222-2222-4222-8222-222222222222" },
  });
  fireEvent.change(screen.getByLabelText("计划生效日期"), {
    target: { value: "2026-11-30" },
  });
  fireEvent.change(screen.getAllByLabelText("证据编号或资料位置")[1]!, {
    target: { value: "EVI-REPORT-v1.2" },
  });
  fireEvent.change(screen.getByLabelText("未完成事项与接收人"), {
    target: { value: "2 项异常处置待接收" },
  });
  fireEvent.change(screen.getByLabelText("未结事项交接编号"), {
    target: { value: "HANDOFF-FR30-001" },
  });
  fireEvent.change(screen.getAllByLabelText("处理依据与后续事项")[1]!, {
    target: { value: "业务流程调整。" },
  });
  fireEvent.click(
    screen.getByLabelText("已核对当前对象、范围、材料版本与本次结论"),
  );
  const exitForm = screen
    .getByRole("button", { name: "登记退出申请" })
    .closest("form");
  assert.ok(exitForm);
  fireEvent.submit(exitForm);
  await waitFor(() => {
    assert.equal(
      calls.filter(
        (call) =>
          call.method === "POST" && call.path.endsWith("/exits"),
      ).length,
      1,
    );
  });
  const created = calls.find(
    (call) => call.method === "POST" && call.path.endsWith("/exits"),
  )!;
  assert.equal(
    created.path,
    `/api/v1/opportunities/scenes/${SCENE}/exits`,
  );
  assert.equal(created.headers["If-Match"], '"2"');
  assert.deepEqual(
    (created.body as Record<string, unknown>).handoff_refs,
    ["HANDOFF-FR30-001"],
  );
  fireEvent.click(screen.getByRole("button", { name: "记录交接回执" }));
  await waitFor(() =>
    assert.ok(screen.getByLabelText("停止新任务结果编号")),
  );
  fireEvent.change(screen.getByLabelText("停止新任务结果编号"), {
    target: { value: "aaaaaaaa-1111-4111-8111-111111111111" },
  });
  fireEvent.change(screen.getByLabelText("未结事项接收结果编号"), {
    target: { value: "bbbbbbbb-2222-4222-8222-222222222222" },
  });
  fireEvent.click(screen.getByRole("button", { name: "确认退出完成" }));
  await waitFor(() => {
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" && call.path.endsWith(`/exits/${EXIT}/receipts`),
      ),
    );
  });
});

test("B10 只读角色不显示复审与退出表单", async (t) => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
      return { body: page([sceneView({ can_manage: false })], 1) };
    }
    if (call.path === `/api/v1/opportunities/scenes/${SCENE}`) {
      return { body: sceneView({ can_manage: false }) };
    }
    if (call.path.includes("/exits")) return { body: page([], 0) };
    if (call.path.includes("/reviews")) return { body: [] };
    return { body: { items: [], as_of: "2026-11-07T03:00:00Z" } };
  });
  await renderPage(<ReviewExitPage {...props(`scene=${SCENE}`, "employee")} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("当前岗位只读，不能登记复审决定"));
  });
  assert.ok(screen.getByText("当前岗位只读，不能登记退出申请"));
});

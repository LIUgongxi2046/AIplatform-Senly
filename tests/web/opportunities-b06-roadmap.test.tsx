import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { RoadmapPage } from "../../apps/web/src/features/opportunities/RoadmapPage";
import {
  installFetch,
  page,
  props,
  renderPage,
  roadmapView,
  sceneView,
} from "./opportunities-harness.tsx";

const SCENE = "55555555-5555-4555-8555-555555555555";

function routes(call: { method: string; path: string }) {
  if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
    return { body: page([sceneView()], 1) };
  }
  if (call.path === `/api/v1/opportunities/scenes/${SCENE}`) {
    return { body: sceneView() };
  }
  if (call.path.includes("/roadmap") && call.method === "GET") {
    return { body: page([roadmapView()], 1) };
  }
  if (call.path.includes("/roadmap") && call.method === "POST") {
    return { status: 201, body: roadmapView({ revision: "2" }) };
  }
  return undefined;
}

test("B06 展示全部场景计划并可登记新的建设计划", async (t) => {
  const calls = installFetch(routes);
  await renderPage(<RoadmapPage {...props(`scene=${SCENE}`, "governance")} />);
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("阶段与下一步核查")));
  assert.ok(screen.getByText("P0"));
  fireEvent.change(screen.getByLabelText("近期目标"), {
    target: { value: "完成广东 128 家门店经营日报应用" },
  });
  fireEvent.change(screen.getByLabelText("长期目标"), {
    target: { value: "扩展至其他运营区域" },
  });
  fireEvent.change(screen.getByLabelText("依赖"), {
    target: { value: "销售指标 v1.6；门店对象 v2.1" },
  });
  fireEvent.change(screen.getByLabelText("资源"), {
    target: { value: "运营 2 人；开发 2 人" },
  });
  fireEvent.change(screen.getByLabelText("验收条件"), {
    target: { value: "日报核对时间减少 30%。" },
  });
  fireEvent.change(screen.getByLabelText("接收人编号"), {
    target: { value: "22222222-2222-4222-8222-222222222222" },
  });
  fireEvent.change(screen.getByLabelText("决定版本"), {
    target: { value: "ROADMAP-v1.4" },
  });
  fireEvent.change(screen.getByLabelText("证据编号或资料位置"), {
    target: { value: "EVI-REPORT-v1.2" },
  });
  fireEvent.change(screen.getByLabelText("处理依据与后续事项"), {
    target: { value: "业务任务与资料完整。" },
  });
  const form = screen
    .getByRole("button", { name: "保存建设计划" })
    .closest("form");
  assert.ok(form);
  fireEvent.submit(form);
  await waitFor(() => {
    assert.equal(calls.filter((call) => call.method === "POST").length, 1);
  });
  const created = calls.find((call) => call.method === "POST")!;
  assert.equal(
    created.path,
    `/api/v1/opportunities/scenes/${SCENE}/roadmap`,
  );
  assert.equal(created.headers["If-Match"], '"2"');
  assert.deepEqual(
    (created.body as Record<string, unknown>).dependencies,
    ["销售指标 v1.6", "门店对象 v2.1"],
  );
  assert.equal(
    (created.body as Record<string, unknown>).receiver_id,
    "22222222-2222-4222-8222-222222222222",
  );
});

test("B06 只读角色保留计划记录但不显示登记表单", async (t) => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
      return { body: page([sceneView({ can_manage: false })], 1) };
    }
    if (call.path === `/api/v1/opportunities/scenes/${SCENE}`) {
      return { body: sceneView({ can_manage: false }) };
    }
    return { body: page([roadmapView()], 1) };
  });
  await renderPage(<RoadmapPage {...props(`scene=${SCENE}`, "employee")} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("当前岗位只读，不能登记建设计划"));
  });
  assert.equal(
    screen.queryByRole("button", { name: "保存建设计划" }),
    null,
  );
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SceneDetailPage } from "../../apps/web/src/features/opportunities/SceneDetailPage";
import {
  exitView,
  historyEntry,
  installFetch,
  page,
  props,
  renderPage,
  reviewView,
  roadmapView,
  sceneView,
  scoreView,
} from "./opportunities-harness.tsx";

const SCENE = "55555555-5555-4555-8555-555555555555";

function handler(call: { method: string; path: string }) {
  if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
    return { body: page([sceneView()], 1) };
  }
  if (call.path === `/api/v1/opportunities/scenes/${SCENE}`) {
    return { body: sceneView() };
  }
  if (call.path.includes("/scores")) {
    return { body: page([scoreView()], 1) };
  }
  if (call.path.includes("/roadmap")) {
    return { body: page([roadmapView()], 1) };
  }
  if (call.path.includes("/reviews")) {
    return { body: [reviewView()] };
  }
  if (call.path.includes("/exits")) {
    return { body: page([exitView()], 1) };
  }
  if (call.path.includes("/history")) {
    return { body: { items: [historyEntry()], as_of: "2026-11-07T03:00:00Z" } };
  }
  return undefined;
}

test("B03 读取场景、评分、计划、评审、退出与处理记录", async (t) => {
  const calls = installFetch(handler);
  await renderPage(
    <SceneDetailPage {...props(`scene=${SCENE}`, "governance")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("日报数据与结算记录一致。"));
  });
  const paths = calls.map((call) => call.path);
  assert.ok(paths.some((path) => path.includes(`/scenes/${SCENE}/scores`)));
  assert.ok(paths.some((path) => path.includes(`/scenes/${SCENE}/roadmap`)));
  assert.ok(paths.some((path) => path.includes(`/scenes/${SCENE}/reviews`)));
  assert.ok(paths.some((path) => path.includes(`/scenes/${SCENE}/exits`)));
  assert.ok(paths.some((path) => path.includes(`/scenes/${SCENE}/history`)));
  assert.ok(screen.getByText("已准入"));
  assert.ok(screen.getByText("2 项跨日退款待复核"));
  assert.ok(screen.getByText("92.00 / 100"));
  assert.ok(screen.getByText("当前准入有效。"));
  assert.ok(screen.getByText("评分 1 条 · 计划 1 条 · 评审 1 条 · 退出 1 条"));
});

test("B03 缺少FR27当前准入时显示未准入与待补条件", async (t) => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
      return {
        body: page([
          sceneView({
            readiness_ref: null,
            readiness_revision: null,
            readiness_state: "PENDING_EVIDENCE",
            readiness_label: "未准入",
            readiness_missing: ["尚未引用 FR27 当前准入记录"],
          }),
        ]),
      };
    }
    if (call.path === `/api/v1/opportunities/scenes/${SCENE}`) {
      return {
        body: sceneView({
          readiness_ref: null,
          readiness_revision: null,
          readiness_state: "PENDING_EVIDENCE",
          readiness_label: "未准入",
          readiness_missing: ["尚未引用 FR27 当前准入记录"],
        }),
      };
    }
    if (call.path.includes("/scores") || call.path.includes("/roadmap")) {
      return { body: page([], 0) };
    }
    if (call.path.includes("/reviews")) return { body: [] };
    if (call.path.includes("/exits")) return { body: page([], 0) };
    return { body: { items: [], as_of: "2026-11-07T03:00:00Z" } };
  });
  await renderPage(
    <SceneDetailPage {...props(`scene=${SCENE}`, "governance")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("未准入")));
  assert.ok(screen.getByText("尚未引用 FR27 当前准入记录"));
});

test("B03 场景不可用时显示原错误而没有伪造场景内容", async (t) => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
      return { body: page([], 0) };
    }
    return {
      status: 404,
      body: {
        code: "SCENE_UNAVAILABLE",
        request_id: "12121212-1212-4212-8212-121212121212",
        message: "当前范围没有对应建设场景",
        retryable: false,
        recovery_action: "READ_CURRENT",
        related_refs: [],
      },
    };
  });
  await renderPage(
    <SceneDetailPage {...props(`scene=${SCENE}`, "governance")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText("当前范围没有对应建设场景")),
  );
});

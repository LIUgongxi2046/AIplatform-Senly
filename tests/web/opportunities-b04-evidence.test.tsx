import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { EvidencePage } from "../../apps/web/src/features/opportunities/EvidencePage";
import {
  evidenceView,
  installFetch,
  page,
  props,
  renderPage,
  sceneView,
} from "./opportunities-harness.tsx";

const SCENE = "55555555-5555-4555-8555-555555555555";

function routes(call: { method: string; path: string }) {
  if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
    return { body: page([sceneView()], 1) };
  }
  if (call.method === "GET" && call.path.startsWith("/api/v1/opportunities/evidence?")) {
    return { body: page([evidenceView()], 1) };
  }
  if (
    call.method === "POST"
    && call.path === `/api/v1/opportunities/scenes/${SCENE}/evidence`
  ) {
    return { status: 201, body: evidenceView({ title: "新证据" }) };
  }
  return undefined;
}

test("B04 按场景读取证据并可查看来源", async (t) => {
  const calls = installFetch(routes);
  await renderPage(<EvidencePage {...props(`scene=${SCENE}`, "governance")} />);
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("门店操作访谈")));
  assert.ok(
    calls.some(
      (call) =>
        call.path.startsWith("/api/v1/opportunities/evidence?")
        && call.path.includes(`scene_id=${SCENE}`),
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "查看来源" }));
  await waitFor(() => {
    assert.ok(screen.getByText("访谈记录第 3 页"));
  });
  assert.ok(screen.getByText("仅覆盖 12 家门店。"));
});

test("B04 登记证据通过POST写入同场景并刷新列表", async (t) => {
  const calls = installFetch(routes);
  await renderPage(<EvidencePage {...props(`scene=${SCENE}`, "governance")} />);
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("门店操作访谈")));
  fireEvent.click(screen.getByRole("button", { name: "登记证据" }));
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "登记场景证据" })));
  fireEvent.change(screen.getByLabelText("证据名称"), {
    target: { value: "新证据" },
  });
  fireEvent.change(screen.getByLabelText("来源"), {
    target: { value: "SIMULATED 访谈" },
  });
  fireEvent.change(screen.getByLabelText("资料版本"), {
    target: { value: "v1.0" },
  });
  fireEvent.change(screen.getByLabelText("原文位置或业务编号"), {
    target: { value: "记录 1" },
  });
  fireEvent.change(screen.getByLabelText("行业事实"), {
    target: { value: "行业事实" },
  });
  fireEvent.change(screen.getByLabelText("证据局限"), {
    target: { value: "证据局限" },
  });
  fireEvent.change(screen.getByLabelText("适用业务环节"), {
    target: { value: "经营日报" },
  });
  fireEvent.change(screen.getByLabelText("核查依据与局限说明"), {
    target: { value: "访谈依据" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存证据记录" }));
  await waitFor(() => {
    assert.equal(calls.filter((call) => call.method === "POST").length, 1);
  });
  const created = calls.find((call) => call.method === "POST")!;
  assert.equal(
    created.path,
    `/api/v1/opportunities/scenes/${SCENE}/evidence`,
  );
  assert.equal(
    (created.body as Record<string, unknown>).title,
    "新证据",
  );
  assert.equal(
    (created.body as Record<string, unknown>).scene_id,
    SCENE,
  );
  assert.match(created.headers["Idempotency-Key"] ?? "", /^create-evidence-/);
});

test("B04 非管理岗位为只读并显示空白状态", async (t) => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/scenes?")) {
      return { body: page([sceneView({ can_manage: false })], 1) };
    }
    return { body: page([], 0) };
  });
  await renderPage(<EvidencePage {...props("", "employee")} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("当前岗位只能查看证据，不能登记新证据"));
  });
  assert.ok(screen.getByText("没有找到相关记录"));
  assert.equal(screen.queryByRole("button", { name: "登记证据" }), null);
});

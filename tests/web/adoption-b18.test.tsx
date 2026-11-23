import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ExpansionReviewPage } from "../../apps/web/src/features/adoption/ExpansionReviewPage";
import {
  expansionView,
  installFetch,
  page,
  props,
  renderPage,
} from "./adoption-harness.tsx";

test("B18 渲染跨域扩展评审表单并提交申请", async () => {
  const calls = installFetch((call) => {
    if (call.method === "POST" && call.path.startsWith("/api/v1/expansion-reviews")) {
      return { status: 201, body: expansionView() };
    }
    if (call.path.startsWith("/api/v1/expansion-reviews")) {
      return { body: page([], 0) };
    }
    return undefined;
  });
  await renderPage(<ExpansionReviewPage {...props()} />);
  const { screen, waitFor, fireEvent } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("新增业务范围"));
  });
  fireEvent.change(screen.getByLabelText("新增业务范围"), {
    target: { value: "广西运营中心" },
  });
  fireEvent.change(screen.getByLabelText("与原业务的差异"), {
    target: { value: "区域指标映射差异" },
  });
  fireEvent.change(screen.getByLabelText("新增测试与接收岗位"), {
    target: { value: "广西运营主管" },
  });
  fireEvent.change(screen.getByLabelText("计划预算（元）"), {
    target: { value: "2000.00" },
  });
  fireEvent.change(screen.getByLabelText("处理依据与后续事项"), {
    target: { value: "复用广东能力扩展广西" },
  });
  fireEvent.click(
    screen.getByLabelText("已核对当前对象、范围、材料版本与本次结论"),
  );
  fireEvent.click(screen.getByRole("button", { name: "提交评审" }));
  await waitFor(() => {
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" &&
          call.path.startsWith("/api/v1/expansion-reviews"),
      ),
    );
  });
});

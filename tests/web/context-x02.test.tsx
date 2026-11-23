import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { DataProcessingPolicyPage } from "../../apps/web/src/features/context/DataProcessingPolicyPage";
import {
  dataProcessingPolicyView,
  installFetch,
  props,
  renderPage,
} from "./context-harness.tsx";

test("X02 读取保留策略并展示处理区域与保留规则", async () => {
  const calls = installFetch((call) => {
    if (
      call.method === "GET" &&
      call.path === "/api/v1/context/data-processing-policy"
    ) {
      return { body: dataProcessingPolicyView() };
    }
    return undefined;
  });
  await renderPage(<DataProcessingPolicyPage {...props()} />, "/X02");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(
      screen.getByRole("heading", { name: "数据处理与保留策略", level: 1 }),
    ),
  );
  assert.ok(screen.getByText("当前服务商"));
  assert.ok(screen.getByText("任务保留"));
  assert.ok(screen.getByText("审计保留"));
  assert.equal(
    (screen.getByLabelText("当前服务商") as HTMLInputElement).value,
    "企业统一模型网关",
  );
  assert.equal(calls[0]?.path, "/api/v1/context/data-processing-policy");
});

test("X02 保存策略提交到接口并携带修改值", async () => {
  const calls = installFetch((call) => {
    if (
      call.method === "GET" &&
      call.path === "/api/v1/context/data-processing-policy"
    ) {
      return { body: dataProcessingPolicyView() };
    }
    if (
      call.method === "POST" &&
      call.path === "/api/v1/context/data-processing-policy"
    ) {
      return {
        body: dataProcessingPolicyView({
          processing_region: "企业自有区域",
          export_permission: "仅管理员",
        }),
      };
    }
    return undefined;
  });
  await renderPage(<DataProcessingPolicyPage {...props()} />, "/X02");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(
      screen.getByRole("heading", { name: "数据处理与保留策略", level: 1 }),
    ),
  );
  fireEvent.change(screen.getByLabelText("处理区域"), {
    target: { value: "企业自有区域" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存策略" }));
  await waitFor(() =>
    assert.ok(calls.some((call) => call.method === "POST")),
  );
  const write = calls.find((call) => call.method === "POST");
  assert.equal(write?.path, "/api/v1/context/data-processing-policy");
  assert.equal(
    (write?.body as Record<string, unknown>).processing_region,
    "企业自有区域",
  );
});

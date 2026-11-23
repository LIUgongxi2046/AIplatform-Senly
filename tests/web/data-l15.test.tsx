import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { RecoveryPage } from "../../apps/web/src/features/data/RecoveryPage";
import {
  installFetch,
  props,
  recoveryPage,
  recoveryRecordView,
  renderPage,
} from "./data-harness.tsx";

test("L15 读取恢复记录并登记恢复验证", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/data/recovery")) {
      return { body: recoveryPage() };
    }
    if (call.method === "POST" && call.path === "/api/v1/data/recovery") {
      return { body: recoveryRecordView(), status: 201 };
    }
    return undefined;
  });
  await renderPage(<RecoveryPage {...props("")} />, "/L15");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "依赖服务恢复", level: 1 })),
  );
  assert.ok(screen.getByText("经营指标同步"));
  fireEvent.change(screen.getByPlaceholderText("已核对当前对象、资料版本与责任岗位"), {
    target: { value: "已核对原 Run 与业务回执" },
  });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "恢复或创建关联任务" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" && call.path === "/api/v1/data/recovery",
      ),
    ),
  );
});

test("L15 没有可恢复 Run 时显示提示", async () => {
  installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/data/recovery")) {
      return { body: recoveryPage({ runs: [], records: [] }) };
    }
    return undefined;
  });
  await renderPage(<RecoveryPage {...props("")} />, "/L15");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "依赖服务恢复", level: 1 })),
  );
  assert.ok(screen.getByText("当前范围没有可恢复的 Run。"));
});

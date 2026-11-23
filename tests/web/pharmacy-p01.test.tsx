import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { PharmacyServicePage } from "../../apps/web/src/features/pharmacy/PharmacyServicePage";
import {
  installFetch,
  props,
  renderPage,
  taskView,
} from "./pharmacy-harness.tsx";

test("P01 读取药事服务任务列表", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/pharmacy/tasks?")) {
      return {
        body: {
          items: [taskView()],
          next_cursor: null,
          total: 1,
        },
      };
    }
    return undefined;
  });
  await renderPage(<PharmacyServicePage {...props()} />, "/P01");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "药事服务" })),
  );
  assert.ok(
    calls.some((call) => call.path.startsWith("/api/v1/pharmacy/tasks?limit=8")),
  );
  assert.ok(screen.getByText("商品说明书版本核查"));
  assert.ok(screen.getByText("DOC-1107-0132"));
  assert.ok(screen.getAllByText("待复核").length > 0);
});

test("P01 按状态筛选", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/pharmacy/tasks?")) {
      return { body: { items: [], next_cursor: null, total: 0 } };
    }
    return undefined;
  });
  await renderPage(<PharmacyServicePage {...props()} />, "/P01");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("没有找到相关药事任务")));
  fireEvent.click(screen.getByRole("tab", { name: "待复核" }));
  await waitFor(() =>
    assert.ok(calls.some((call) => call.path.includes("status=%E5%BE%85%E5%A4%8D%E6%A0%B8"))),
  );
});

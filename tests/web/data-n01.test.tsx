import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { SourceListPage } from "../../apps/web/src/features/data/SourceListPage";
import {
  installFetch,
  props,
  renderPage,
  sourcePage,
  sourceView,
} from "./data-harness.tsx";

test("N01 读取数据来源列表并按状态筛选", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/data/sources?")) {
      return { body: sourcePage([sourceView(), sourceView({ source_id: "SRC-SUP", name: "供应商资质档案", status: "PARTIAL_FAILED", status_label: "部分失败" })]) };
    }
    return undefined;
  });
  await renderPage(<SourceListPage {...props("")} />, "/N01");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("门店库存明细")));
  assert.ok(
    calls.some((call) => call.path.startsWith("/api/v1/data/sources?")),
  );
  fireEvent.change(screen.getByPlaceholderText("搜索来源、系统、负责人或连接类型"), {
    target: { value: "库存" },
  });
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "GET" &&
          call.path.includes("query=%E5%BA%93%E5%AD%98"),
      ),
    ),
  );
});

test("N01 无数据时显示空状态", async () => {
  installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/data/sources?")) {
      return { body: sourcePage([]) };
    }
    return undefined;
  });
  await renderPage(<SourceListPage {...props("")} />, "/N01");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("没有找到数据来源")));
});

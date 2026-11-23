import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ValueVerificationPage } from "../../apps/web/src/features/adoption/ValueVerificationPage";
import {
  installFetch,
  page,
  props,
  renderPage,
  valueRecordView,
} from "./adoption-harness.tsx";

test("B17 读取价值记录并渲染财务核验表单", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/value-records")) {
      return { body: page([valueRecordView()], 1) };
    }
    return undefined;
  });
  await renderPage(<ValueVerificationPage {...props()} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("财务核验结论"));
  });
  assert.ok(calls.some((call) => call.path.startsWith("/api/v1/value-records")));
  assert.ok(screen.getByRole("button", { name: "确认核验" }));
  assert.ok(screen.getByText("证据编号或资料位置"));
});

test("B17 无价值记录显示等待状态", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/value-records")) {
      return { body: page([], 0) };
    }
    return undefined;
  });
  await renderPage(<ValueVerificationPage {...props()} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("需要先登记价值记录才能核验"));
  });
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { BusinessValuePage } from "../../apps/web/src/features/adoption/BusinessValuePage";
import {
  adoptionView,
  installFetch,
  page,
  props,
  renderPage,
  valueRecordView,
} from "./adoption-harness.tsx";

test("B15 读取采用队列并渲染业务任务总量", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/adoption")) {
      return { body: page([adoptionView()], 1) };
    }
    if (call.path.startsWith("/api/v1/value-records")) {
      return { body: page([valueRecordView()], 1) };
    }
    return undefined;
  });
  await renderPage(<BusinessValuePage {...props()} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("1480"));
  });
  assert.ok(calls.some((call) => call.path.startsWith("/api/v1/adoption?")));
  assert.ok(screen.getByText("广东运营中心经营日报采用队列"));
});

test("B15 空白队列显示空状态", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/adoption")) {
      return { body: page([], 0) };
    }
    return undefined;
  });
  await renderPage(<BusinessValuePage {...props()} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("当前范围没有记录"));
  });
});

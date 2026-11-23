import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { RequestsPage } from "../../apps/web/src/features/opportunities/RequestsPage";
import {
  installFetch,
  page,
  props,
  renderPage,
  requestView,
} from "./opportunities-harness.tsx";

test("B01 读取本人需求与状态计数并进入需求进度", async (t) => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/requests/summary")) {
      return {
        body: {
          counts: { PendingMaterial: 1, Developing: 1, AwaitingAcceptance: 2 },
          total: 8,
          as_of: "2026-11-07T03:00:00Z",
        },
      };
    }
    if (call.path.startsWith("/api/v1/opportunities/requests?")) {
      return { body: page([requestView()], 8) };
    }
    return undefined;
  });
  const view = await renderPage(<RequestsPage {...props()} />);
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("日报跨日退款核对"));
  });
  assert.match(calls[0]?.path ?? "", /summary\?scope=mine/);
  assert.match(calls[1]?.path ?? "", /requests\?scope=mine&limit=8/);
  assert.ok(screen.getByRole("button", { name: /全部 8/ }));
  assert.ok(screen.getByRole("button", { name: /待补充 1/ }));
  assert.ok(screen.getByRole("button", { name: /待我验收 2/ }));
  view.unmount();
});

test("B01 切换状态筛选会按服务端状态重新请求", async (t) => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/requests/summary")) {
      return {
        body: {
          counts: { PendingMaterial: 1 },
          total: 1,
          as_of: "2026-11-07T03:00:00Z",
        },
      };
    }
    return {
      body: page([
        requestView({
          status: "PendingMaterial",
          status_label: "待补充",
          can_accept: false,
          can_supplement: true,
        }),
      ]),
    };
  });
  await renderPage(<RequestsPage {...props()} />);
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("日报跨日退款核对")));
  fireEvent.click(screen.getByRole("button", { name: /待补充 1/ }));
  await waitFor(() => {
    assert.ok(
      calls.some((call) =>
        call.path.includes("status=PendingMaterial"),
      ),
    );
    assert.ok(screen.getByRole("link", { name: "补充资料" }));
  });
});

test("B01 空白与无权限分别显示可恢复状态", async (t) => {
  const emptyCalls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/requests/summary")) {
      return {
        body: {
          counts: {},
          total: 0,
          as_of: "2026-11-07T03:00:00Z",
        },
      };
    }
    return { body: page([], 0) };
  });
  const emptyView = await renderPage(<RequestsPage {...props()} />);
  const { screen, waitFor, cleanup } = await import("@testing-library/react");
  await waitFor(() => {
    assert.ok(screen.getByText("没有找到相关记录"));
  });
  assert.equal(emptyCalls.length, 2);
  emptyView.unmount();
  cleanup();
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/opportunities/requests/summary")) {
      return { body: { counts: {}, total: 0, as_of: "2026-11-07T03:00:00Z" } };
    }
    return {
      status: 403,
      body: {
        code: "OPPORTUNITY_SCOPE_DENIED",
        request_id: "12121212-1212-4212-8212-121212121212",
        message: "当前请求超出授权动作",
        retryable: false,
        recovery_action: "REAUTHENTICATE",
        related_refs: [],
      },
    };
  });
  await renderPage(<RequestsPage {...props()} />);
  await waitFor(() => {
    assert.ok(screen.getByText("当前没有访问权限"));
  });
  assert.ok(screen.getByText("当前请求超出授权动作"));
});

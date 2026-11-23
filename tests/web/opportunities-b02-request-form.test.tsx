import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { RequestFormPage } from "../../apps/web/src/features/opportunities/RequestFormPage";
import {
  installFetch,
  page,
  props,
  renderPage,
  requestView,
} from "./opportunities-harness.tsx";

test("B02 新建需求通过POST提交并携带幂等键", async (t) => {
  const calls = installFetch((call) => {
    if (call.method === "POST" && call.path === "/api/v1/opportunities/requests") {
      return {
        status: 201,
        body: requestView({ status: "Evaluating", status_label: "评估中" }),
      };
    }
    return { body: page([], 0) };
  });
  await renderPage(<RequestFormPage {...props()} />);
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  fireEvent.change(screen.getByLabelText("需求名称"), {
    target: { value: "会员分单物流解释" },
  });
  fireEvent.change(screen.getByLabelText("所属部门"), {
    target: { value: "运营管理中心" },
  });
  fireEvent.change(screen.getByLabelText("适用部门、门店与人群"), {
    target: { value: "线上订单客服组" },
  });
  fireEvent.change(screen.getByLabelText("当前问题与希望得到的结果"), {
    target: { value: "区分订单、包裹与待回执状态。" },
  });
  fireEvent.change(screen.getByLabelText("如何验收"), {
    target: { value: "需补充 5 份跨仓拆单样例。" },
  });
  fireEvent.change(screen.getByLabelText("材料名称或资料位置"), {
    target: { value: "业务流程与异常清单-v1.1.xlsx" },
  });
  const form = screen.getByRole("button", { name: "提交需求" }).closest("form");
  assert.ok(form);
  fireEvent.submit(form);
  await waitFor(() => {
    assert.equal(calls.filter((call) => call.method === "POST").length, 1);
  });
  const create = calls.find((call) => call.method === "POST")!;
  assert.equal(create.path, "/api/v1/opportunities/requests");
  assert.equal((create.body as Record<string, unknown>).intent, "submit");
  assert.equal(
    (create.body as Record<string, unknown>).department,
    "运营管理中心",
  );
  assert.match(create.headers["Idempotency-Key"] ?? "", /^create-request-/);
});

test("B02 补充材料通过PATCH携带If-Match与当前版本", async (t) => {
  const request_id = "44444444-4444-4444-8444-444444444444";
  const calls = installFetch((call) => {
    if (call.method === "GET") {
      return {
        body: requestView({
          request_id,
          status: "PendingMaterial",
          status_label: "待补充",
          can_supplement: true,
          can_accept: false,
        }),
      };
    }
    return {
      body: requestView({
        request_id,
        version: "2",
        status: "Evaluating",
        status_label: "评估中",
      }),
    };
  });
  await renderPage(<RequestFormPage {...props(`request=${request_id}`)} />);
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByDisplayValue("日报跨日退款核对")));
  const form = screen
    .getByRole("button", { name: "提交补充材料" })
    .closest("form");
  assert.ok(form);
  fireEvent.submit(form);
  await waitFor(() => {
    assert.equal(calls.filter((call) => call.method === "PATCH").length, 1);
  });
  const update = calls.find((call) => call.method === "PATCH")!;
  assert.equal(
    update.path,
    `/api/v1/opportunities/requests/${request_id}`,
  );
  assert.equal(update.headers["If-Match"], '"1"');
  assert.match(update.headers["Idempotency-Key"] ?? "", /^supplement-request-/);
});

test("B02 已交付与重复请求分别显示只读和原冲突结果", async (t) => {
  installFetch(() => ({
    body: requestView({
      status: "Delivered",
      status_label: "已交付",
      can_supplement: false,
      can_accept: false,
    }),
  }));
  const view = await renderPage(
    <RequestFormPage {...props("request=44444444-4444-4444-8444-444444444444")} />,
  );
  const { screen, fireEvent, waitFor, cleanup } = await import(
    "@testing-library/react"
  );
  await waitFor(() => {
    assert.ok(screen.getByText("当前状态为 已交付，不能再补充材料"));
  });
  view.unmount();
  cleanup();
  installFetch((call) => {
    if (call.method === "POST") {
      return {
        status: 409,
        body: {
          code: "IDEMPOTENCY_KEY_REUSED",
          request_id: "12121212-1212-4212-8212-121212121212",
          message: "重复请求的内容已经变化",
          retryable: false,
          recovery_action: "READ_CURRENT",
          related_refs: [],
        },
      };
    }
    return { body: page([], 0) };
  });
  await renderPage(<RequestFormPage {...props()} />);
  fireEvent.change(screen.getByLabelText("需求名称"), {
    target: { value: "重复需求" },
  });
  fireEvent.change(screen.getByLabelText("所属部门"), {
    target: { value: "运营管理中心" },
  });
  fireEvent.change(screen.getByLabelText("适用部门、门店与人群"), {
    target: { value: "线上订单客服组" },
  });
  fireEvent.change(screen.getByLabelText("当前问题与希望得到的结果"), {
    target: { value: "重复提交。" },
  });
  fireEvent.change(screen.getByLabelText("如何验收"), {
    target: { value: "重复验收。" },
  });
  fireEvent.change(screen.getByLabelText("材料名称或资料位置"), {
    target: { value: "重复样例.xlsx" },
  });
  const form = screen.getByRole("button", { name: "提交需求" }).closest("form");
  assert.ok(form);
  fireEvent.submit(form);
  await waitFor(() => {
    assert.ok(screen.getByText("重复请求的内容已经变化"));
  });
});

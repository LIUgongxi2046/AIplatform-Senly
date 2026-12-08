import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ApprovalTimelinessPage } from "../../apps/web/src/features/operations/ApprovalTimelinessPage";
import {
  APPROVAL_ID,
  CASE_ID,
  RECOMMENDATION_ID,
  installFetch,
  props,
  renderPage,
  timelinessView,
} from "./operations-harness.tsx";

const SEARCH = `approval=${APPROVAL_ID}&case=${CASE_ID}`;

test("L11 过期审批显示原因并重新发起审批", async () => {
  const calls = installFetch(() => ({ body: timelinessView() }));
  await renderPage(<ApprovalTimelinessPage {...props(SEARCH)} />, "/L11");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("审批已超过有效期")));
  assert.match(calls[0]?.path ?? "", /\/timeliness$/);
  assert.ok(screen.getByText("APP-1107-0248"));
  assert.ok(screen.getByText("abc123"));
  assert.ok(screen.getByText("def456"));
  const retry = screen.getAllByRole("link", { name: "重新发起审批" })[0];
  assert.match(
    retry?.getAttribute("href") ?? "",
    new RegExp(
      `^/I05\\?recommendation=${RECOMMENDATION_ID}&case=${CASE_ID}`,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "保存处理记录" }));
  await waitFor(() =>
    assert.ok(
      screen.getByText("处理记录已保存在此设备草稿，尚未提交原审批。"),
    ),
  );
});

test("L11 有效审批返回审批详情入口", async () => {
  installFetch(() => ({
    body: timelinessView({
      state: "Valid",
      label: "当前审批有效",
      description: "审批参数、有效期与当前库存一致，可以继续核查执行条件。",
      can_resubmit: false,
      recovery_route: "I06",
    }),
  }));
  await renderPage(<ApprovalTimelinessPage {...props(SEARCH)} />, "/L11");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前审批有效")));
  const detail = screen.getAllByRole("link", { name: "查看审批详情" })[0];
  assert.match(detail?.getAttribute("href") ?? "", /^\/I06\?approval=/);
  assert.ok(screen.queryByRole("link", { name: "重新发起审批" }) === null);
});

test("L11 缺少审批编号不发起请求", async () => {
  const calls = installFetch(() => ({ body: timelinessView() }));
  await renderPage(<ApprovalTimelinessPage {...props("")} />, "/L11");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("缺少审批编号")));
  assert.equal(calls.length, 0);
});

import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { RecommendationPage } from "../../apps/web/src/features/operations/RecommendationPage";
import {
  CASE_ID,
  RECOMMENDATION_ID,
  installFetch,
  inventoryView,
  props,
  recommendationView,
  renderPage,
} from "./operations-harness.tsx";

const SEARCH = `recommendation=${RECOMMENDATION_ID}&case=${CASE_ID}`;

test("I04 修改建议数量并确认同一建议版本", async () => {
  const calls = installFetch((call) => {
    if (call.method === "PATCH")
      return {
        body: recommendationView({
          version: "2",
          status: "Confirmed",
          status_label: "已确认",
          quantity: "60",
          confirmed_by: "11111111-1111-4111-8111-111111111111",
          confirmed_name: "SIMULATED员工",
          can_confirm: false,
          can_apply: true,
        }),
      };
    if (call.path.startsWith("/api/v1/inventory/recommendations/"))
      return { body: recommendationView() };
    if (call.path.startsWith("/api/v1/inventory/exceptions/"))
      return { body: inventoryView() };
    return undefined;
  });
  await renderPage(<RecommendationPage {...props(SEARCH)} />, "/I04");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText("维生素C片 · 广州天河体育西店")),
  );
  assert.ok(screen.getByText(/RULE RULE-INV-1.0/));
  assert.ok(screen.getByText(/wms-20261107-1024/));
  const quantity = screen.getByLabelText("建议数量") as HTMLInputElement;
  assert.equal(quantity.value, "56");
  fireEvent.change(quantity, { target: { value: "60" } });
  fireEvent.change(screen.getByPlaceholderText("填写核查依据或补充事项"), {
    target: { value: "按门店补货需求确认" },
  });
  fireEvent.click(screen.getByRole("checkbox"));
  const buttons = screen.getAllByRole("button", { name: "确认建议" });
  fireEvent.click(buttons[buttons.length - 1]!);
  await waitFor(() =>
    assert.ok(calls.some((call) => call.method === "PATCH")),
  );
  const patch = calls.find((call) => call.method === "PATCH");
  assert.equal(
    patch?.path,
    `/api/v1/inventory/recommendations/${RECOMMENDATION_ID}`,
  );
  assert.equal(patch?.headers["If-Match"], '"1"');
  assert.equal((patch?.body as Record<string, unknown>).quantity, "60");
  assert.equal((patch?.body as Record<string, unknown>).intent, "confirm");
  assert.equal(
    (patch?.body as Record<string, unknown>).reason,
    "按门店补货需求确认",
  );
});

test("I04 已确认建议为只读并保留申请入口", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/inventory/recommendations/"))
      return {
        body: recommendationView({
          status: "Confirmed",
          status_label: "已确认",
          confirmed_name: "SIMULATED员工",
          can_confirm: false,
          can_apply: true,
        }),
      };
    return { body: inventoryView() };
  });
  await renderPage(<RecommendationPage {...props(SEARCH)} />, "/I04");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText("维生素C片 · 广州天河体育西店")),
  );
  assert.equal(document.querySelector("#review-form"), null);
  const approve = screen.getByRole("link", { name: "确认建议" });
  assert.match(approve.getAttribute("href") ?? "", /^\/I05\?recommendation=/);
  assert.ok(screen.getByText("已确认"));
});

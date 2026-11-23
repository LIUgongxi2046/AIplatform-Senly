import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { AcceptanceTaskSetPage } from "../../apps/web/src/features/acceptance/AcceptanceTaskSetPage";
import { props, renderPage } from "./group9-harness.tsx";

test("B12 显示任务集范围与登记验收任务集", async () => {
  await renderPage(
    <AcceptanceTaskSetPage {...props("scene=SCENE-REPORT", "governance")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("region", { name: "登记验收任务集" })),
  );
  assert.equal(
    (screen.getByRole("option", { name: "门店经营日报" }) as HTMLOptionElement)
      .selected,
    true,
  );
  assert.ok(screen.getByRole("button", { name: "保存待执行任务集" }));
  assert.ok(screen.getByLabelText("验收名称"));
  assert.ok(screen.getByLabelText("批准范围"));
});

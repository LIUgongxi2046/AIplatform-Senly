import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ItemAcceptancePage } from "../../apps/web/src/features/acceptance/ItemAcceptancePage";
import {
  acceptanceView,
  installFetch,
  itemPage,
  itemView,
  props,
  renderPage,
} from "./group9-harness.tsx";

const ID = "44444444-4444-4444-8444-444444444444";

test("B25 读取断言与核查记录并显示追加核查意见", async () => {
  const calls = installFetch((call) => {
    if (call.path === `/api/v1/acceptances/${ID}`) {
      return { body: acceptanceView() };
    }
    if (call.path === `/api/v1/acceptances/${ID}/items`) {
      return { body: itemPage([itemView()]) };
    }
    return undefined;
  });
  await renderPage(
    <ItemAcceptancePage {...props(`scene=SCENE-REPORT&acceptance=${ID}`, "governance")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("逐条核查记录")));
  assert.ok(screen.getByText("追加核查意见"));
  assert.ok(screen.getByText("正常样例符合业务口径"));
  assert.ok(screen.getByRole("button", { name: "追加核查记录" }));
  assert.ok(calls.some((call) => call.path === `/api/v1/acceptances/${ID}/items`));
});

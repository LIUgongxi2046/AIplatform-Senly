import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { HandoverPage } from "../../apps/web/src/features/acceptance/HandoverPage";
import {
  acceptanceView,
  installFetch,
  props,
  renderPage,
} from "./group9-harness.tsx";

const ID = "44444444-4444-4444-8444-444444444444";

test("B14 读取验收记录并显示登记运营移交", async () => {
  const calls = installFetch((call) => {
    if (call.path === `/api/v1/acceptances/${ID}`) {
      return { body: acceptanceView() };
    }
    if (call.path === `/api/v1/acceptances/${ID}/handover`) {
      return { body: null };
    }
    return undefined;
  });
  await renderPage(
    <HandoverPage {...props(`scene=SCENE-REPORT&acceptance=${ID}`, "governance")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("登记运营移交")));
  assert.ok(screen.getByLabelText("接收团队与人员"));
  assert.ok(screen.getByRole("button", { name: "保存核查记录" }));
  assert.ok(calls.some((call) => call.path === `/api/v1/acceptances/${ID}/handover`));
});

import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { LoginPage } from "../../apps/web/src/features/identity/SessionPages";
import { renderIdentityScreen } from "./identity-render-harness";

test("L01 员工登录提供企业账号入口与服务条款链接", async (t) => {
  const { screen } = await renderIdentityScreen(
    t,
    <LoginPage />,
    () => ({ status: 404, body: {} }),
  );
  const heading = screen.getByRole("heading", { name: "登录 Senly", level: 1 });
  const card = heading.closest(".login-card");
  assert.ok(card);
  assert.equal(
    screen.getByRole("img", { name: "Senly 助手" }).getAttribute("src"),
    "/prototype/assets/master/ip-welcome.png",
  );
  assert.equal(card.querySelector(".login-org")?.textContent, "大药业集团");
  assert.equal(
    screen.getByRole("link", { name: "企业账号登录" }).getAttribute("href"),
    "/api/v1/auth/login",
  );
  assert.equal(
    screen.getByRole("link", { name: "服务条款与隐私说明" }).getAttribute("href"),
    "/L05",
  );
});

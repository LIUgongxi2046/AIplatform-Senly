import assert from "node:assert/strict";
import test from "node:test";
import ContextConfigPage from "../../apps/web/src/features/assets/ContextConfigPage";
import {
  contextView,
  fakeApi,
  installDom,
  renderPage,
  skillView,
} from "./assets-harness";

test("FR31 S03 读取上下文配置并显示保存入口", async (t) => {
  const dom = await installDom();
  const { cleanup } = await import("@testing-library/react");
  const { api } = fakeApi({
    "/api/v1/skills/00000000-0000-4000-8000-000000000010": skillView(),
    "/api/v1/context-profiles/00000000-0000-4000-8000-000000000018":
      contextView(),
  });
  t.after(() => {
    cleanup();
    dom.window.close();
  });
  const view = await renderPage(ContextConfigPage, api, {
    skill: "00000000-0000-4000-8000-000000000010",
  });
  await view.findByDisplayValue("32000");
  assert.ok(view.getByRole("button", { name: "保存配置草稿" }));
  assert.ok(view.getByDisplayValue("研发工程师"));
});

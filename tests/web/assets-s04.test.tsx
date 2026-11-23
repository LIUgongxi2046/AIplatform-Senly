import assert from "node:assert/strict";
import test from "node:test";
import DependencyCheckPage from "../../apps/web/src/features/assets/DependencyCheckPage";
import {
  fakeApi,
  installDom,
  renderPage,
  skillView,
} from "./assets-harness";

test("FR31 S04 显示固定依赖并提供校验入口", async (t) => {
  const dom = await installDom();
  const { cleanup } = await import("@testing-library/react");
  const { api } = fakeApi({
    "/api/v1/skills/00000000-0000-4000-8000-000000000010": skillView(),
  });
  t.after(() => {
    cleanup();
    dom.window.close();
  });
  const view = await renderPage(DependencyCheckPage, api, {
    skill: "00000000-0000-4000-8000-000000000010",
  });
  await view.findByText("固定依赖与登记定位");
  assert.ok(view.getByRole("button", { name: "校验当前版本" }));
  assert.ok(view.getByText("上下文"));
});

import assert from "node:assert/strict";
import test from "node:test";
import SkillDirectoryPage from "../../apps/web/src/features/assets/SkillDirectoryPage";
import {
  fakeApi,
  installDom,
  renderPage,
  skillView,
} from "./assets-harness";

test("FR31 S01 读取Skills资产并渲染名称与状态", async (t) => {
  const dom = await installDom();
  const { cleanup } = await import("@testing-library/react");
  const { api } = fakeApi({
    "/api/v1/skills?limit=100": {
      items: [skillView()],
      next_cursor: null,
      as_of: "2026-01-01T00:00:00Z",
    },
  });
  t.after(() => {
    cleanup();
    dom.window.close();
  });
  const view = await renderPage(SkillDirectoryPage, api);
  await view.findByText("SIMULATED代码变更与合并检查");
  assert.ok(view.getAllByText("草稿").length > 0);
  assert.ok(view.getByRole("link", { name: "新建 Skill" }));
});

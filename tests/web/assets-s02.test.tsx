import assert from "node:assert/strict";
import test from "node:test";
import SkillDetailPage from "../../apps/web/src/features/assets/SkillDetailPage";
import {
  fakeApi,
  installDom,
  packageView,
  renderPage,
  skillView,
} from "./assets-harness";

test("FR31 S02 读取Skill详情与配套文件", async (t) => {
  const dom = await installDom();
  const { cleanup } = await import("@testing-library/react");
  const { api } = fakeApi({
    "/api/v1/skills/00000000-0000-4000-8000-000000000010": skillView(),
    "/api/v1/skills/00000000-0000-4000-8000-000000000010/package":
      packageView(),
  });
  t.after(() => {
    cleanup();
    dom.window.close();
  });
  const view = await renderPage(SkillDetailPage, api, {
    skill: "00000000-0000-4000-8000-000000000010",
  });
  await view.findAllByText(/SIMULATED代码变更与合并检查/);
  await view.findByText("配套文件");
  assert.ok(view.getAllByText("SKILL.md").length > 0);
  assert.ok(view.getAllByText("templates/result.md").length > 0);
});

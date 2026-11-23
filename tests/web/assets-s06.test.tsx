import assert from "node:assert/strict";
import test from "node:test";
import AssetTransferPage from "../../apps/web/src/features/assets/AssetTransferPage";
import {
  fakeApi,
  installDom,
  packageView,
  renderPage,
  skillView,
} from "./assets-harness";

test("FR31 S06 显示资产包文件与导出入口", async (t) => {
  const dom = await installDom();
  const { cleanup } = await import("@testing-library/react");
  const { api } = fakeApi({
    "/api/v1/skills/00000000-0000-4000-8000-000000000010": skillView(),
    "/api/v1/skills/00000000-0000-4000-8000-000000000010/package":
      packageView(),
    "/api/v1/skills/00000000-0000-4000-8000-000000000010/versions": {
      items: [],
      next_cursor: null,
      as_of: "2026-01-01T00:00:00Z",
    },
  });
  t.after(() => {
    cleanup();
    dom.window.close();
  });
  const view = await renderPage(AssetTransferPage, api, {
    skill: "00000000-0000-4000-8000-000000000010",
  });
  await view.findByText("包含文件");
  assert.ok(view.getByRole("button", { name: "下载完整资产包" }));
  assert.ok(view.getByRole("button", { name: "下载 SKILL.md" }));
  assert.ok(view.getByText(/templates\/result.md/));
});

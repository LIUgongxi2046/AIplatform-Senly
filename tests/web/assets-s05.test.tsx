import assert from "node:assert/strict";
import test from "node:test";
import DeliveryTemplatePage from "../../apps/web/src/features/assets/DeliveryTemplatePage";
import {
  fakeApi,
  installDom,
  packageView,
  renderPage,
  skillView,
} from "./assets-harness";

test("FR31 S05 显示Markdown模板与填充结果", async (t) => {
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
  const view = await renderPage(DeliveryTemplatePage, api, {
    skill: "00000000-0000-4000-8000-000000000010",
  });
  await view.findByDisplayValue(/# \{\{merge_request\}\} 代码审查/, {}, {
    timeout: 10000,
  });
  assert.ok(view.getByRole("button", { name: "保存模板草稿" }));
  assert.ok(view.getByRole("button", { name: "下载模板" }));
});

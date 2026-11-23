import assert from "node:assert/strict";
import test from "node:test";
import ArtifactDirectoryPage from "../../apps/web/src/features/assets/ArtifactDirectoryPage";
import {
  artifactView,
  fakeApi,
  installDom,
  renderPage,
} from "./assets-harness";

test("FR31 W12 读取成果文件并显示交付状态", async (t) => {
  const dom = await installDom();
  const { cleanup } = await import("@testing-library/react");
  const { api } = fakeApi({
    "/api/v1/artifacts?limit=100": {
      items: [artifactView()],
      next_cursor: null,
      as_of: "2026-01-01T00:00:00Z",
    },
  });
  t.after(() => {
    cleanup();
    dom.window.close();
  });
  const view = await renderPage(ArtifactDirectoryPage, api);
  await view.findByText("SIMULATED门店经营日报");
  assert.ok(view.getAllByText("已发布").length > 0);
  assert.ok(view.getByRole("button", { name: /查看SIMULATED门店经营日报/ }));
});

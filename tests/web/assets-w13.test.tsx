import assert from "node:assert/strict";
import test from "node:test";
import ArtifactReviewPage from "../../apps/web/src/features/assets/ArtifactReviewPage";
import {
  artifactView,
  deliveryView,
  fakeApi,
  installDom,
  renderPage,
} from "./assets-harness";

test("FR31 W13 读取待接收成果与交付记录", async (t) => {
  const dom = await installDom();
  const { cleanup } = await import("@testing-library/react");
  const { api } = fakeApi({
    "/api/v1/artifacts/00000000-0000-4000-8000-000000000040?artifact_version=1":
      artifactView(),
    "/api/v1/asset-deliveries?artifact_id=00000000-0000-4000-8000-000000000040&limit=100":
      {
        items: [deliveryView()],
        next_cursor: null,
        as_of: "2026-01-01T00:00:00Z",
      },
  });
  t.after(() => {
    cleanup();
    dom.window.close();
  });
  const view = await renderPage(ArtifactReviewPage, api, {
    artifact: "00000000-0000-4000-8000-000000000040",
    version: "1",
  });
  await view.findByText("交付记录");
  assert.ok(
    view.getAllByRole("button", { name: "确认接收当前成果" }).length > 0,
  );
  assert.ok(view.getAllByText("已交付").length > 0);
});

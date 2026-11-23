import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ObjectRelationPage } from "../../apps/web/src/features/ontology/ObjectRelationPage";
import {
  installFetch,
  objectPage,
  objectView,
  props,
  relationPage,
  relationView,
  renderPage,
} from "./group9-harness.tsx";

test("N13 显示来源与定义、同来源定义与下游工具", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/objects?")) {
      return { body: objectPage([objectView()]) };
    }
    if (call.path === "/api/v1/relations") {
      return { body: relationPage([relationView()]) };
    }
    if (call.path.includes("/consumers")) {
      return { body: { items: [], next_cursor: null } };
    }
    return undefined;
  });
  await renderPage(
    <ObjectRelationPage {...props("definition=OBJ-STORE", "developer")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("来源与定义")));
  assert.ok(screen.getByText("同来源定义"));
  assert.ok(screen.getByText("Store → StockBatch"));
  assert.ok(calls.some((call) => call.path === "/api/v1/relations"));
});

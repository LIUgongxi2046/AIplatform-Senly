import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { ObjectDefinitionPage } from "../../apps/web/src/features/ontology/ObjectDefinitionPage";
import {
  installFetch,
  objectPage,
  objectView,
  props,
  renderPage,
} from "./group9-harness.tsx";

test("N09 按标识读取对象并显示当前对象与保存定义", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/objects?")) {
      return { body: objectPage([objectView()]) };
    }
    return undefined;
  });
  await renderPage(
    <ObjectDefinitionPage {...props("definition=OBJ-STORE", "developer")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("当前对象")));
  assert.ok(calls.some((call) => call.path.startsWith("/api/v1/objects?query=OBJ-STORE")));
  assert.ok(screen.getByText("门店"));
  assert.ok(screen.getByRole("button", { name: "保存定义" }));
});

test("N09 没有对应对象时仍显示登记表单", async () => {
  const calls = installFetch(() => ({ body: objectPage([]) }));
  await renderPage(
    <ObjectDefinitionPage {...props("definition=OBJ-STORE", "developer")} />,
  );
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("button", { name: "保存定义" })));
  assert.ok(calls.some((call) => call.path.startsWith("/api/v1/objects?")));
});

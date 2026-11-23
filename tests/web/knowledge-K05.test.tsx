import assert from "node:assert/strict";
import test from "node:test";
import {
  cleanup,
  defaultHandler,
  fireEvent,
  renderKnowledgeScreen,
  text,
  waitFor,
} from "./knowledge-harness";

test("K05 资料权限与生效读取当前配置并保存权限草稿", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K05",
    defaultHandler,
    { document: "40000000-0000-4000-8000-000000000001" },
  );
  await waitFor(() => assert.match(text(view.container), /草稿权限与生效范围/));
  assert.ok(
    view.calls.some((call) =>
      call.url.endsWith("/permissions"),
    ),
  );
  const roles = view.container.querySelector<HTMLInputElement>('input[name="roles"]')!;
  assert.equal(roles.value, "运营岗位，运营主管");
  fireEvent.change(roles, { target: { value: "运营岗位，运营主管，库存专员" } });
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.method === "POST" &&
          call.url.endsWith("/permissions") &&
          (call.body as { allowed_roles: string }).allowed_roles.includes("库存专员"),
      ),
    ),
  );
});

test("K05 无发布权限时表单只读", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K05",
    (request) =>
      request.url.endsWith("/permissions")
        ? { body: { ...defaultHandler(request).body } }
        : request.url.includes("/documents/")
          ? {
              body: {
                ...(defaultHandler(request).body as object),
                can_publish: false,
              },
            }
          : defaultHandler(request),
    { document: "40000000-0000-4000-8000-000000000001" },
  );
  await waitFor(() => assert.match(text(view.container), /草稿权限与生效范围/));
  const submit = [...view.container.querySelectorAll("button")].find(
    (button) => button.textContent?.trim() === "保存权限草稿",
  )!;
  assert.equal(submit.hasAttribute("disabled"), true);
});

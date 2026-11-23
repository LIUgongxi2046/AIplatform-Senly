import assert from "node:assert/strict";
import test from "node:test";
import {
  cleanup,
  defaultHandler,
  fireEvent,
  parseTaskView,
  renderKnowledgeScreen,
  text,
  waitFor,
} from "./knowledge-harness";

test("K03 解析与提取读取导入记录和字段并保存核查", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K03",
    defaultHandler,
    { import: "60000000-0000-4000-8000-000000000001" },
  );
  await waitFor(() => assert.match(text(view.container), /提取与核查/));
  assert.ok(
    view.calls.some((call) =>
      call.url.includes("/api/v1/knowledge/imports/60000000-0000-4000-8000-000000000001"),
    ),
  );
  assert.match(text(view.container), /责任人/);
  const basis = view.container.querySelector<HTMLInputElement>(
    'input[name^="basis-"]',
  )!;
  assert.equal(basis.value, "原文一致");

  const checkbox = view.container.querySelector<HTMLInputElement>(
    'form input[type="checkbox"]',
  )!;
  fireEvent.click(checkbox);
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.url.endsWith("/extraction") &&
          call.method === "POST" &&
          (call.body as { confirmed: boolean }).confirmed === true,
      ),
    ),
  );
});

test("K03 分别保存不同原文位置的同名字段", async (t) => {
  t.after(cleanup);
  const fields = [
    { ...parseTaskView.fields[0], original_locator: "第 1 页，第 3 行" },
    { ...parseTaskView.fields[0], original_locator: "第 2 页，第 3 行" },
  ];
  const view = await renderKnowledgeScreen(
    "K03",
    (request) => request.url.includes("/parse-tasks")
      ? { body: { items: [{ ...parseTaskView, fields }], as_of: parseTaskView.created_at } }
      : defaultHandler(request),
    { import: parseTaskView.import_id },
  );
  const values = () => view.container.querySelectorAll<HTMLInputElement>('input[name^="reviewed-"]');
  await waitFor(() => assert.equal(values().length, 2));
  fireEvent.change(values()[0]!, { target: { value: "第一页复核值" } });
  fireEvent.change(values()[1]!, { target: { value: "第二页复核值" } });
  fireEvent.click(view.container.querySelector<HTMLInputElement>('form input[type="checkbox"]')!);
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() => {
    const call = view.calls.find(({ url, method }) => url.endsWith("/extraction") && method === "POST");
    assert.deepEqual((call?.body as { fields: unknown } | undefined)?.fields, [
      { ...fields[0], reviewed_value: "第一页复核值" },
      { ...fields[1], reviewed_value: "第二页复核值" },
    ]);
  });
});

test("K03 等待解析时显示等待状态", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K03",
    (request) => {
      if (request.url.includes("/parse-tasks")) {
        return {
          body: {
            items: [
              {
                task_id: "70000000-0000-4000-8000-000000000001",
                import_id: "60000000-0000-4000-8000-000000000001",
                status: "Running",
                progress: 40,
                parser: "Markdown 标题与文本段",
                result_ref: null,
                error_message: null,
                started_at: null,
                finished_at: null,
                created_at: "2026-11-08T02:00:00Z",
                fields: [],
              },
            ],
            as_of: "2026-11-08T02:00:00Z",
          },
        };
      }
      return defaultHandler(request);
    },
    { import: "60000000-0000-4000-8000-000000000001" },
  );
  await waitFor(() => assert.match(text(view.container), /等待处理/));
  assert.match(text(view.container), /正在提取/);
});

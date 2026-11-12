import assert from "node:assert/strict";
import test from "node:test";
import { parseRoute } from "../../apps/web/src/app/routes.ts";

test("AC-C05 Given 对象链接 When 读取hash Then 保留页面和全部参数", () => {
  const route = parseRoute(
    "#R02?run=original&version=9007199254740993&environment=sim&filter=a&filter=b",
  );
  assert.equal(route.screen_id, "R02");
  assert.equal(route.params.get("run"), "original");
  assert.equal(route.params.get("version"), "9007199254740993");
  assert.deepEqual(route.params.getAll("filter"), ["a", "b"]);
});

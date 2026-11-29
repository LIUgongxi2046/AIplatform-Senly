import assert from "node:assert/strict";
import test from "node:test";
import { evaluationOrigin, parseRoute, projectTabHref } from "../../apps/web/src/app/routes.ts";
import { sectionHref } from "../../apps/web/src/app/section-route.ts";

test("AC-C05 Given 对象链接 When 读取hash Then 保留页面和全部参数", () => {
  const route = parseRoute(
    "#R02?run=original&version=9007199254740993&environment=sim&filter=a&filter=b",
  );
  assert.equal(route.screen_id, "R02");
  assert.equal(route.params.get("run"), "original");
  assert.equal(route.params.get("version"), "9007199254740993");
  assert.deepEqual(route.params.getAll("filter"), ["a", "b"]);
});

test("项目评估及独立评估来源随栏目、书签和返回地址保留", () => {
  const query = new URLSearchParams({project:"inventory",application:"inventory",return:"#D01?view=list"});
  const scoped = parseRoute("#"+projectTabHref("J01",query));
  assert.equal(scoped.params.get("evalFrom"),"D01");
  for (const id of ["J02","J03","J04","J05","J06","J07","J08"]) {
    const tab = parseRoute(sectionHref("J01",scoped.params,"#"+id));
    assert.equal(tab.screen_id,id);
    assert.deepEqual([...tab.params],[...scoped.params]);
  }
  query.set("return","#J01");
  assert.equal(evaluationOrigin(query),"J01");
  query.set("evalFrom","J01");
  assert.equal(parseRoute("#"+projectTabHref("J04",query)).params.get("evalFrom"),"J01");
  assert.equal(sectionHref("J04",scoped.params,"#D01"),"#D01");
  assert.equal(sectionHref("J04",scoped.params,"#J04?project=daily-report"),"#J04?project=daily-report");
});

test("同一对象内的栏目继承对象编号，切换对象和返回目录使用目标地址", () => {
  const source = new URLSearchParams({source:"inventory",version:"2"});
  assert.equal(parseRoute(sectionHref("N02",source,"#N03")).params.get("source"),"inventory");
  assert.equal(sectionHref("N02",source,"#N03?source=daily-report"),"#N03?source=daily-report");
  assert.equal(sectionHref("N02",source,"#N01"),"#N01");
});

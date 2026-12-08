import assert from "node:assert/strict";
import test from "node:test";
import { readFile, readdir } from "node:fs/promises";
import { basename } from "node:path";

const prototypeDir = new URL(
  "../../design/ui/new/Senly_AIplatform_v10/",
  import.meta.url,
);
const stylesDir = new URL(
  "../../apps/web/src/styles/prototype/",
  import.meta.url,
);

function importsOf(css) {
  return [...css.matchAll(/@import\s+["']([^"']+)["']\s*;/g)].map(
    (match) => match[1],
  );
}

test("AC-WEB-RENDERER styles/prototype 按原型 link 顺序导入并保持规则原样", async () => {
  const [indexHtml, prototypeCss] = await Promise.all([
    readFile(new URL("index.html", prototypeDir), "utf8"),
    readFile(new URL("prototype.css", stylesDir), "utf8"),
  ]);
  const links = [
    ...indexHtml.matchAll(
      /<link\s+rel="stylesheet"\s+href="([^"]+)"/g,
    ),
  ].map((match) => match[1]);
  assert.deepEqual(links, [
    "business.css",
    "assets/vendor/editors.css",
    "features.css",
    "studio.css",
    "workspace-refinement.css",
    "business-contracts.css",
    "experience-v3.css",
    "product-assets-v3.css",
    "conversation-scenarios-v6.css",
    "agent-observability-v3.css",
    "heysenly-v3.css",
    "business-scenarios-v4.css",
    "developer-workspace-v4.css",
    "capability-scenarios-v4.css",
    "employee-usage-v4.css",
    "experience-v4.css",
    "developer-experience-v7.css",
    "knowledge-workspace-v7.css",
    "workspace-v7.css",
    "navigation-v7.css",
    "workspace-shell-v9.css",
    "layout-v9.css",
    "governance-upgrade-v11.css",
  ]);

  // editors.css 是第三方编辑器样式，不在本目录维护。
  const expected = links.filter(
    (link) => link !== "assets/vendor/editors.css",
  );
  const imported = importsOf(prototypeCss);
  assert.deepEqual(imported.map((path) => basename(path)), expected);
  const localStyles = imported.filter((path) => path.startsWith("./"));

  const directory = await readdir(stylesDir);
  assert.deepEqual(
    directory.filter((name) => name.endsWith(".css")).sort(),
    [...localStyles.map((path) => basename(path)), "prototype.css"].sort(),
  );

  for (const path of imported) {
    const name = basename(path);
    const deployed = new URL(path, stylesDir);
    if (name === "governance-upgrade-v11.css") {
      assert.equal(deployed.href, new URL(name, prototypeDir).href);
    }
    const [source, copied] = await Promise.all([
      readFile(new URL(name, prototypeDir), "utf8"),
      readFile(deployed, "utf8"),
    ]);
    assert.equal(copied, source, `${name} 内容与原型不一致`);
    assert.ok(source.length > 0, `${name} 内容为空`);
  }
});

test("AC-WEB-RENDERER 原型样式源不存在 scene-governance-v7.css", async () => {
  // 原型 index.html 未引用该文件，目录中也没有对应样式源。
  // 交付清单登记该名称时需要设计源补齐后再按 <link> 位置导入。
  const names = await readdir(prototypeDir);
  assert.equal(names.includes("scene-governance-v7.css"), false);
  const [prototypeCss, indexHtml] = await Promise.all([
    readFile(new URL("prototype.css", stylesDir), "utf8"),
    readFile(new URL("index.html", prototypeDir), "utf8"),
  ]);
  assert.equal(importsOf(prototypeCss).includes("scene-governance-v7.css"), false);
  assert.equal(indexHtml.includes("scene-governance-v7.css"), false);
});

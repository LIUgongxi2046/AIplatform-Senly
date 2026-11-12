import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { URL } from "node:url";

const root = new URL("../../", import.meta.url);
const readJson = (path) =>
  JSON.parse(readFileSync(new URL(path, root), "utf8"));

test("AC-C01 npm锁文件覆盖全部正式工作区", () => {
  const lock = readJson("package-lock.json");
  for (const path of [
    "apps/web",
    "apps/desktop",
    "apps/browser-extension",
    "packages/contracts",
  ]) {
    const project = readJson(`${path}/package.json`);
    assert.equal(lock.packages[path].version, project.version);
    assert.ok(project.scripts.typecheck);
    assert.ok(project.scripts.build);
  }
});

test("AC-C01 TypeScript严格检查与Web正式依赖已经配置", () => {
  const config = readJson("tsconfig.base.json");
  assert.equal(config.compilerOptions.strict, true);
  assert.equal(config.compilerOptions.noUncheckedIndexedAccess, true);
  const web = readJson("apps/web/package.json");
  for (const name of [
    "react",
    "react-dom",
    "react-router",
    "@tanstack/react-query",
    "zustand",
    "react-hook-form",
  ]) {
    assert.ok(web.dependencies[name]);
  }
});

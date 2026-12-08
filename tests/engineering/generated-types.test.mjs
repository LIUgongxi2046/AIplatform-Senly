import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath, URL } from "node:url";
import { compileFromFile } from "json-schema-to-typescript";
import ts from "typescript";

const root = new URL("../../", import.meta.url);

function syntaxTree(node, file) {
  const children = [];
  ts.forEachChild(node, (child) => {
    children.push(syntaxTree(child, file));
  });
  return {
    kind: node.kind,
    text: children.length === 0 ? node.getText(file) : null,
    children,
  };
}

function declarations(source) {
  const file = ts.createSourceFile("types.ts", source, ts.ScriptTarget.Latest);
  const result = new Map();
  for (const statement of file.statements) {
    if (
      ts.isInterfaceDeclaration(statement) ||
      ts.isTypeAliasDeclaration(statement)
    ) {
      result.set(statement.name.text, syntaxTree(statement, file));
    }
  }
  return result;
}

test("AC-C02 TypeScript类型与共享Schema生成结果一致", async () => {
  const generated = await compileFromFile(
    fileURLToPath(new URL("design/lld/shared.schema.json", root)),
    { unreachableDefinitions: true, bannerComment: "" },
  );
  const current = declarations(
    readFileSync(new URL("packages/contracts/src/index.ts", root), "utf8"),
  );
  const expected = declarations(generated);
  expected.delete("Senly");
  assert.deepEqual([...current.keys()].sort(), [...expected.keys()].sort());
  for (const [name, tokens] of current) {
    assert.deepEqual(tokens, expected.get(name), name);
  }
});

for (const [name, rootName] of [
  ["core", "Senly"],
  ["tools", "Senly"],
  ["native", "HeySenly"],
  ["runtime", "Senly"],
  ["cases", "Senly"],
  ["opportunities", "Senly"],
  ["assets", "Senly"],
  ["catalog", "Senly"],
  ["knowledge", "Senly"],
  ["capabilities", "Senly"],
  ["data", "Senly"],
  ["personal", "Senly"],
  ["quality", "Senly"],
  ["governance", "Senly"],
  ["governance-upgrade-v1.8.0", null],
  ["value", "Senly"],
  ["identity", "Senly"],
  ["metering", "Senly"],
  ["model-export", "Senly"],
]) {
  test(`AC-C02 ${name}类型与跨文件Schema生成结果一致`, () => {
    const generated = execFileSync(
      "node",
      [
        fileURLToPath(new URL("packages/contracts/scripts/preview.mjs", root)),
        name,
        "typescript",
      ],
      { encoding: "utf8" },
    );
    const current = declarations(
      readFileSync(new URL(`packages/contracts/src/${name}.ts`, root), "utf8"),
    );
    const expected = declarations(generated);
    expected.delete(rootName);
    assert.deepEqual([...current.keys()].sort(), [...expected.keys()].sort());
    for (const [name, tree] of current) {
      assert.deepEqual(tree, expected.get(name), name);
    }
  });
}

import { readFile } from "node:fs/promises";
import process from "node:process";
import { URL } from "node:url";
import $RefParser from "@apidevtools/json-schema-ref-parser";
import { compile } from "json-schema-to-typescript";

const root = new URL("../../../", import.meta.url);
const schemas = new Map();
const names = new Map();
for (const name of [
  "shared",
  "tools",
  "core",
  "native",
  "runtime",
  "cases",
  "opportunities",
  "assets",
  "catalog",
  "knowledge",
  "capabilities",
  "data",
  "personal",
  "quality",
  "governance",
  "governance-upgrade-v1.8.0",
  "value",
  "identity",
  "metering",
  "model-export",
]) {
  const schema = JSON.parse(
    await readFile(new URL(`design/lld/${name}.schema.json`, root), "utf8"),
  );
  schemas.set(schema.$id, schema);
  names.set(name, schema);
}

const name = process.argv[2];
const mode = process.argv[3];
if (!names.has(name) || !["schema", "typescript"].includes(mode)) {
  throw new Error("需要指定已登记Schema名称和schema或typescript预览格式");
}

const options = {
  resolve: {
    file: false,
    http: false,
    registered: {
      order: 1,
      canRead: () => true,
      read: (file) => {
        if (!schemas.has(file.url)) {
          throw new Error(`Schema依赖未登记 ${file.url}`);
        }
        return schemas.get(file.url);
      },
    },
  },
};

const bundled = await $RefParser.bundle(
  JSON.parse(JSON.stringify(names.get(name))),
  options,
);
if (mode === "schema") {
  process.stdout.write(JSON.stringify(bundled));
} else {
  process.stdout.write(
    await compile(bundled, `${name}Protocol`, {
      unreachableDefinitions: true,
      bannerComment: "",
      $refOptions: options,
    }),
  );
}

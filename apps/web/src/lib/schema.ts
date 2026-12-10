import { Ajv2020 } from "ajv/dist/2020.js";
import { fullFormats } from "ajv-formats/dist/formats.js";
import shared from "../../../../design/lld/shared.schema.json";
import core from "../../../../design/lld/core.schema.json";
import tools from "../../../../design/lld/tools.schema.json";
import runtime from "../../../../design/lld/runtime.schema.json";
import assets from "../../../../design/lld/assets.schema.json";
import catalog from "../../../../design/lld/catalog.schema.json";
import identity from "../../../../design/lld/identity.schema.json";
import capabilities from "../../../../design/lld/capabilities.schema.json";
import governance from "../../../../design/lld/governance.schema.json";
import governanceUpgrade from "../../../../design/lld/governance-upgrade-v1.8.0.schema.json";
import metering from "../../../../design/lld/metering.schema.json";
import knowledge from "../../../../design/lld/knowledge.schema.json";
import data from "../../../../design/lld/data.schema.json";
import quality from "../../../../design/lld/quality.schema.json";
import opportunities from "../../../../design/lld/opportunities.schema.json";
import personal from "../../../../design/lld/personal.schema.json";
import cases from "../../../../design/lld/cases.schema.json";
import value from "../../../../design/lld/value.schema.json";
import native from "../../../../design/lld/native.schema.json";
import modelExport from "../../../../design/lld/model-export.schema.json";
import type { ValidateFunction } from "ajv";

const ajv = new Ajv2020({ strict: false, allErrors: true, inlineRefs: false });
const validators = new Map<string, ValidateFunction>();
for (const [name, format] of Object.entries(fullFormats))
  ajv.addFormat(name, format);
for (const schema of [
  shared,
  core,
  tools,
  runtime,
  assets,
  catalog,
  identity,
  capabilities,
  governance,
  governanceUpgrade,
  metering,
  knowledge,
  data,
  quality,
  opportunities,
  personal,
  cases,
  value,
  native,
  modelExport,
])
  ajv.addSchema(schema);

export function validator<T>(
  schema_id: string,
  name: string,
): ValidateFunction<T> {
  const reference = `${schema_id}#/$defs/${name}`;
  if (!validators.has(reference))
    validators.set(reference, ajv.compile({ $ref: reference }));
  return validators.get(reference)! as ValidateFunction<T>;
}

export function arrayValidator<T>(schema_id: string, definitions: readonly string[]): ValidateFunction<T[]> {
  const references = definitions.map((name) => ({ $ref: `${schema_id}#/$defs/${name}` }));
  const key = JSON.stringify(references);
  if (!validators.has(key)) {
    validators.set(key, ajv.compile({ type: "array", items: { anyOf: references } }));
  }
  return validators.get(key)! as ValidateFunction<T[]>;
}

export function checked<T>(validate: ValidateFunction<T>, value: unknown): T {
  if (!validate(value)) throw new Error("服务数据未通过Schema校验");
  return value;
}

export const sharedValidator = <T>(name: string) =>
  validator<T>(shared.$id, name);
export const coreValidator = <T>(name: string) => validator<T>(core.$id, name);
export const runtimeValidator = <T>(name: string) =>
  validator<T>(runtime.$id, name);

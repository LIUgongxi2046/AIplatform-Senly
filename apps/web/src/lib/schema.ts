import { Ajv2020 } from "ajv/dist/2020.js";
import { fullFormats } from "ajv-formats/dist/formats.js";
import shared from "../../../../design/lld/shared.schema.json";
import core from "../../../../design/lld/core.schema.json";
import tools from "../../../../design/lld/tools.schema.json";
import runtime from "../../../../design/lld/runtime.schema.json";
import type { ValidateFunction } from "ajv";

const ajv = new Ajv2020({ strict: false, allErrors: true });
const validators = new Map<string, ValidateFunction>();
for (const [name, format] of Object.entries(fullFormats))
  ajv.addFormat(name, format);
ajv.addSchema(shared);
ajv.addSchema(core);
ajv.addSchema(tools);
ajv.addSchema(runtime);

export function validator<T>(
  schema_id: string,
  name: string,
): ValidateFunction<T> {
  const reference = `${schema_id}#/$defs/${name}`;
  if (!validators.has(reference))
    validators.set(reference, ajv.compile({ $ref: reference }));
  return validators.get(reference)! as ValidateFunction<T>;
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

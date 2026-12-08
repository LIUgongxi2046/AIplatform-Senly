import type { ValidateFunction } from "ajv";
import type { ScreenProps } from "../../app/SenlyApplication";
import { arrayValidator, checked, validator } from "../../lib/schema";

export const ontologyPath = "/api/v1/ontology";

export const ontologyValidator = <T>(name: string) =>
  validator<T>("urn:senly:lld:governance-upgrade:1.8.0", name);

export const ontologyArrayValidator = <T>(...names: string[]) =>
  arrayValidator<T>("urn:senly:lld:governance-upgrade:1.8.0", names);

export async function readOntologyList<T>(
  api: ScreenProps["api"], path: string, validate: ValidateFunction<T>, signal: AbortSignal,
) {
  const document: unknown = await (await api.response(`${ontologyPath}/${path}`, signal)).json();
  if (!Array.isArray(document)) throw new Error("服务返回的本体记录格式无效");
  return document.map((entry: unknown) => checked(validate, entry));
}

export function downloadPack(pack: object, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(pack, null, 2)], {
    type: "application/json",
  }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${name}.json`;
  link.click();
  URL.revokeObjectURL(url);
}

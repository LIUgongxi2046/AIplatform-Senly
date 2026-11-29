import { useQuery } from "@tanstack/react-query";
import type { ViewContext } from "../../app/context";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import type { ApiClient } from "../../lib/api";
import { readApplicationSchema } from "./api";

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function fieldType(schema: unknown) {
  if (schema === true) return "允许任意值";
  if (schema === false) return "拒绝全部值";
  if (record(schema)) {
    if (typeof schema.type === "string") return schema.type;
    if (Array.isArray(schema.type)) return schema.type.join(" / ");
  }
  return "详见 Schema";
}

export function ApplicationSchemaFields({
  api,
  context,
  reference,
  readable,
  label,
}: {
  api: ApiClient;
  context: ViewContext;
  reference: string;
  readable: boolean;
  label: string;
}) {
  const query = useQuery({
    queryKey: resourceKey(context, "application-schema", reference),
    queryFn: ({ signal }) =>
      readApplicationSchema(api, context, reference, signal),
    enabled: readable,
  });
  const schema = query.data;
  const properties =
    record(schema) && record(schema.properties)
      ? Object.entries(schema.properties)
      : [];
  const required = new Set(
    record(schema) && Array.isArray(schema.required) ? schema.required : [],
  );
  return (
    <section aria-label={label}>
      <h3>{label}</h3>
      {!readable ? (
        <StatusPanel state="denied">当前范围没有 Schema 读取权限</StatusPanel>
      ) : query.isLoading ? (
        <StatusPanel state="loading" />
      ) : query.isError ? (
        <ErrorPanel error={query.error} />
      ) : (
        <>
          <div className="dev4-schema">
            {properties.map(([name, definition]) => (
              <div key={name}>
                <code>{name}</code>
                <span>
                  {fieldType(definition)}
                  {required.has(name) ? " · 必填" : ""}
                </span>
                {record(definition) &&
                  typeof definition.description === "string" && (
                    <small>{definition.description}</small>
                  )}
              </div>
            ))}
          </div>
          {properties.length === 0 && (
            <p className="muted">
              {typeof schema === "boolean"
                ? fieldType(schema)
                : "当前定义没有列出具名字段"}
            </p>
          )}
          <details>
            <summary>查看完整 Schema</summary>
            <pre className="dev4-code">{JSON.stringify(schema, null, 2)}</pre>
          </details>
        </>
      )}
    </section>
  );
}

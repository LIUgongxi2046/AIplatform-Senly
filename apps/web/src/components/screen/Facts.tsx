import type { FieldEntry, FieldValue } from "./types";

/** 字段集合，既支持有序数组，也支持原型 facts({...}) 的对象写法。 */
export type FieldSource =
  | readonly FieldEntry[]
  | Readonly<Record<string, FieldValue>>;

function fieldEntries(fields: FieldSource): FieldEntry[] {
  if (Array.isArray(fields)) return [...fields];
  return Object.entries(fields).map(([name, value]) => ({ name, value }));
}

/** 原型 `facts()` 的显示规则：数组取首项，布尔转已开启/已关闭。 */
export function factText(value: FieldValue) {
  if (Array.isArray(value)) return String(value[0] ?? "");
  if (typeof value === "boolean") return value ? "已开启" : "已关闭";
  return String(value);
}

export interface FactsProps {
  fields: FieldSource;
}

/** 字段列表，对应原型 `facts()`（app.js:17）。 */
export function Facts({ fields }: FactsProps) {
  return (
    <dl className="facts">
      {fieldEntries(fields).map((field) => (
        <div key={field.name}>
          <dt>{field.name}</dt>
          <dd>{factText(field.value)}</dd>
        </div>
      ))}
    </dl>
  );
}

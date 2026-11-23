import type { FieldEntry, FieldValue } from "./types";

const LONG_NAME = /内容|描述|原因|依据|条件|用途|草稿|目标/;

/**
 * 表单字段，对应原型 `input()`（app.js:84）。
 * 控件 id 按字段在原页面字段列表中的序号生成。
 * 传入 onChange 时使用受控取值；省略时按原型输出静态表单值。
 */
export function FieldControl({
  field,
  index,
  onChange,
}: {
  field: FieldEntry;
  index: number;
  onChange?: ((name: string, value: FieldValue) => void) | undefined;
}) {
  const id = `field-${index}`;
  const value = field.value;
  if (typeof value === "boolean") {
    return (
      <label className="switch-field" htmlFor={id}>
        <span>{field.name}</span>
        <input
          id={id}
          name={field.name}
          type="checkbox"
          role="switch"
          {...(onChange
            ? {
                checked: value,
                onChange: (event: { target: { checked: boolean } }) =>
                  onChange(field.name, event.target.checked),
              }
            : { defaultChecked: value })}
        />
      </label>
    );
  }
  if (Array.isArray(value)) {
    return (
      <label className="field" htmlFor={id}>
        {field.name}
        <select
          id={id}
          name={field.name}
          required
          {...(onChange
            ? {
                value: String(value[0] ?? ""),
                onChange: (event: { target: { value: string } }) =>
                  onChange(field.name, event.target.value),
              }
            : { defaultValue: String(value[0] ?? "") })}
        >
          {value.map((option) => (
            <option key={option}>{option}</option>
          ))}
        </select>
      </label>
    );
  }
  const text = String(value);
  const long = text.length > 34 || LONG_NAME.test(field.name);
  const type =
    typeof value === "number"
      ? "number"
      : /^\d{4}-\d{2}-\d{2}$/.test(text)
        ? "date"
        : /^\d{2}:\d{2}$/.test(text)
          ? "time"
          : "text";
  if (long) {
    return (
      <label className="field full" htmlFor={id}>
        {field.name}
        <textarea
          id={id}
          name={field.name}
          rows={3}
          required
          {...(onChange
            ? {
                value: text,
                onChange: (event: { target: { value: string } }) =>
                  onChange(field.name, event.target.value),
              }
            : { defaultValue: text })}
        />
      </label>
    );
  }
  return (
    <label className="field" htmlFor={id}>
      {field.name}
      <input
        id={id}
        name={field.name}
        type={type}
        min={type === "number" ? 0 : undefined}
        step={type === "number" ? "any" : undefined}
        required
        {...(onChange
          ? {
              value: text,
              onChange: (event: { target: { value: string } }) =>
                onChange(field.name, event.target.value),
            }
          : { defaultValue: text })}
      />
    </label>
  );
}

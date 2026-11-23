import type { ReactNode } from "react";

export { Facts, factText } from "./Facts";
export type { FieldSource } from "./Facts";
export { Metrics } from "./Metrics";

/** 内容面板，对应原型 `panel()`（app.js:15）。 */
export function Panel({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="panel panel-pad">
      <div className="panel-head">
        <h2>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

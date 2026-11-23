import { Panel } from "./Panel";
import type { SectionItem } from "./types";

/**
 * 相关记录，对应原型 `related()`（app.js:94）。
 * 原型在这里额外包了一层 `.section-space`。
 */
export function RelatedRecords({ items }: { items: SectionItem[] }) {
  if (items.length === 0) return null;
  return (
    <div className="section-space">
      <Panel title="相关记录">
        <div className="related-links">
          {items.map((item) => (
            <a
              key={item.id}
              className="related-link"
              href={item.href ?? `#${item.id}`}
            >
              {item.label}
            </a>
          ))}
        </div>
      </Panel>
    </div>
  );
}

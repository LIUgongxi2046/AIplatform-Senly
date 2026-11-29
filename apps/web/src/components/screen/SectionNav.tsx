import type { SectionItem } from "./types";
import {useSectionHref} from "../../app/section-route";

/**
 * 模块栏目，对应原型 `sections()`（app.js:47）。
 * 没有栏目时不输出节点。
 */
export function SectionNav({
  items,
  currentId,
  label = "模块功能",
}: {
  items: SectionItem[];
  currentId?: string | undefined;
  label?: string;
}) {
  const scopedHref = useSectionHref();
  if (items.length === 0) return null;
  return (
    <nav className="section-nav" aria-label={label}>
      {items.map((item) => (
        <a
          key={item.id}
          className={
            item.id === currentId ? "section-link selected" : "section-link"
          }
          href={scopedHref(item.href ?? `#${item.id}`)}
        >
          {item.label}
        </a>
      ))}
    </nav>
  );
}

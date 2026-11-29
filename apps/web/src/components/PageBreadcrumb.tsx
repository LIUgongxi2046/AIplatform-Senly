import { Link } from "react-router";
import {useSectionHref} from "../app/section-route";

export function PageBreadcrumb({
  items,
}: {
  items: { id: string; label: string }[];
}) {
  const scopedHref = useSectionHref();
  return (
    <nav className="page-breadcrumb nav7-breadcrumb" aria-label="页面层级">
      {items.map((item, index) => (
        <span key={item.id}>
          {index === items.length - 1 ? (
            <span aria-current="page">{item.label}</span>
          ) : (
            <Link to={scopedHref(`#/${item.id}`).slice(1)}>{item.label}</Link>
          )}
          {index < items.length - 1 && (
            <span className="nav7-separator" aria-hidden="true">
              /
            </span>
          )}
        </span>
      ))}
    </nav>
  );
}

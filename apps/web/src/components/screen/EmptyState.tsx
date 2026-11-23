import { Icon } from "./Icon";

/** 空结果，对应原型 `empty()`（app.js:18）。 */
export function EmptyState({
  title,
  description = "调整筛选条件后重新查询",
  clearLabel = "清除筛选",
  onClear,
}: {
  title: string;
  description?: string | undefined;
  clearLabel?: string | undefined;
  onClear: () => void;
}) {
  return (
    <div className="empty">
      <Icon name="search" />
      <h3>{title}</h3>
      <p>{description}</p>
      <button
        type="button"
        className="button"
        data-action="clear"
        onClick={onClear}
      >
        {clearLabel}
      </button>
    </div>
  );
}

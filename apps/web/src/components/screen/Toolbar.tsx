import { Icon } from "./Icon";
import { ALL_FILTER } from "./catalog-constants";

export interface ToolbarProps {
  statuses: string[];
  activeStatus: string;
  onStatusChange: (status: string) => void;
  query: string;
  onQueryChange: (query: string) => void;
  onExport?: () => void;
  statusLabel?: string;
  searchLabel?: string;
  searchPlaceholder?: string;
  exportLabel?: string;
}

/**
 * 记录筛选与搜索，对应原型 `toolbar()`（app.js:65）。
 * 筛选项由调用方从当前状态列的真实取值传入。
 */
export function Toolbar({
  statuses,
  activeStatus,
  onStatusChange,
  query,
  onQueryChange,
  onExport,
  statusLabel = "记录状态",
  searchLabel = "搜索记录",
  searchPlaceholder = "搜索名称、编号、负责人",
  exportLabel = "导出",
}: ToolbarProps) {
  const values = [...new Set([ALL_FILTER, ...statuses])];
  return (
    <div className="toolbar">
      <div className="filter-tabs" role="tablist" aria-label={statusLabel}>
        {values.map((value) => (
          <button
            key={value}
            role="tab"
            aria-selected={activeStatus === value}
            tabIndex={activeStatus === value ? 0 : -1}
            data-filter={value}
            className={activeStatus === value ? "tab active" : "tab"}
            onClick={() => onStatusChange(value)}
          >
            {value}
          </button>
        ))}
      </div>
      <div className="filters">
        <label className="search-field">
          <Icon name="search" />
          <input
            type="search"
            id="record-search"
            aria-label={searchLabel}
            placeholder={searchPlaceholder}
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
          />
        </label>
        <button
          type="button"
          className="button"
          data-action="export"
          disabled={!onExport}
          onClick={onExport}
        >
          <Icon name="upload" />
          {exportLabel}
        </button>
      </div>
    </div>
  );
}

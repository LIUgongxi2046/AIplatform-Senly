import type { ReactNode } from "react";
import { PrimaryAction } from "./Actions";
import { EmptyState } from "./EmptyState";
import { Metrics } from "./Panel";
import { PageHead } from "./PageHead";
import { Pagination } from "./Pagination";
import type { PaginationProps } from "./Pagination";
import { RecordTable } from "./RecordTable";
import { SectionNav } from "./SectionNav";
import { Toolbar } from "./Toolbar";
import type { ToolbarProps } from "./Toolbar";
import type {
  MetricItem,
  ScreenDefinition,
  SectionItem,
  TableColumn,
  TableRow,
} from "./types";

export interface ListScreenProps {
  screen: ScreenDefinition;
  parent?: SectionItem | undefined;
  actions?: ReactNode;
  breadcrumb?: { id: string; label: string }[] | undefined;
  secondaryNavigation?: ReactNode;
  resultsContent?: ReactNode;
  primaryHref?: string | undefined;
  onPrimaryAction?: (() => void) | undefined;
  metrics?: MetricItem[] | undefined;
  sections?: SectionItem[] | undefined;
  currentSection?: string | undefined;
  toolbar: ToolbarProps;
  table: {
    columns: TableColumn[];
    rows: TableRow[];
    target: string;
    onOpen?: ((row: TableRow) => void) | undefined;
  };
  pagination: PaginationProps;
  empty: {
    title?: string | undefined;
    description?: string | undefined;
    onClear: () => void;
  };
}

/**
 * 列表页，对应原型 `listPage()`（app.js:72）。
 * 结构：标题区 → 指标 → 栏目 → 筛选 → 记录结果（表格或空状态）。
 */
export function ListScreen({
  screen,
  parent,
  actions,
  breadcrumb,
  secondaryNavigation,
  resultsContent,
  primaryHref,
  onPrimaryAction,
  metrics,
  sections,
  currentSection,
  toolbar,
  table,
  pagination,
  empty,
}: ListScreenProps) {
  return (
    <>
      <PageHead
        title={screen.title}
        back={parent}
        breadcrumb={breadcrumb}
        actions={
          actions ?? (
            <PrimaryAction
              label={screen.primary_action}
              href={primaryHref}
              onClick={onPrimaryAction}
            />
          )
        }
      />
      {secondaryNavigation}
      {metrics && metrics.length > 0 ? <Metrics items={metrics} /> : null}
      {secondaryNavigation === undefined && (
        <SectionNav
          items={sections ?? screen.sections}
          currentId={currentSection ?? screen.screen_id}
        />
      )}
      <Toolbar {...toolbar} />
      <div id="record-results">
        {resultsContent !== undefined ? (
          resultsContent
        ) : table.rows.length === 0 ? (
          <EmptyState
            title={empty.title ?? "没有找到相关记录"}
            description={empty.description}
            onClear={empty.onClear}
          />
        ) : (
          <div className="panel">
            <RecordTable
              columns={table.columns}
              rows={table.rows}
              target={table.target}
              onOpen={table.onOpen}
            />
            <Pagination {...pagination} />
          </div>
        )}
      </div>
    </>
  );
}

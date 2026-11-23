import type { ReactNode } from "react";
import { ActionButton } from "./Actions";
import { Facts, Panel } from "./Panel";
import { PageHead } from "./PageHead";
import { SectionNav } from "./SectionNav";
import { Timeline } from "./Timeline";
import type { FieldEntry, PhaseState, ScreenDefinition, SectionItem } from "./types";

export interface TraceScreenProps {
  screen: ScreenDefinition;
  parent?: SectionItem | undefined;
  actions?: ReactNode;
  sections?: SectionItem[] | undefined;
  currentSection?: string | undefined;
  phases: PhaseState[];
  recordHref?: string | undefined;
  fields: FieldEntry[];
  onExport?: (() => void) | undefined;
}

/**
 * 追踪页，对应原型 `tracePage()`（app.js:109）。
 * 结构：标题区 → 栏目 → 执行时间线与调用信息两列。
 */
export function TraceScreen({
  screen,
  parent,
  actions,
  sections,
  currentSection,
  phases,
  recordHref,
  fields,
  onExport,
}: TraceScreenProps) {
  return (
    <>
      <PageHead
        title={screen.title}
        back={parent}
        actions={
          actions ?? (
            <ActionButton label="导出记录" action="export" onClick={onExport} />
          )
        }
      />
      <SectionNav
        items={sections ?? screen.sections}
        currentId={currentSection ?? screen.screen_id}
      />
      <div className="grid-two">
        <Panel title="执行时间线">
          <Timeline phases={phases} recordHref={recordHref} />
        </Panel>
        <Panel title="调用信息">
          <Facts fields={fields} />
        </Panel>
      </div>
    </>
  );
}

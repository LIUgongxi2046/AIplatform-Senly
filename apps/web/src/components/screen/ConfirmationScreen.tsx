import type { ReactNode } from "react";
import { ActionButton } from "./Actions";
import { Icon } from "./Icon";
import { Facts } from "./Panel";
import { PageHead } from "./PageHead";
import { SectionNav } from "./SectionNav";
import type { FieldEntry, ScreenDefinition, SectionItem } from "./types";

export interface ConfirmationScreenProps {
  screen: ScreenDefinition;
  parent?: SectionItem | undefined;
  actions?: ReactNode;
  sections?: SectionItem[] | undefined;
  currentSection?: string | undefined;
  fields: FieldEntry[];
  onCancel: () => void;
  onConfirm: () => void;
}

/**
 * 确认页，对应原型 `confirmationPage()`（app.js:111）。
 * 结构：标题区 → 栏目 → 确认卡片（字段、取消、主操作）。
 */
export function ConfirmationScreen({
  screen,
  parent,
  actions,
  sections,
  currentSection,
  fields,
  onCancel,
  onConfirm,
}: ConfirmationScreenProps) {
  return (
    <>
      <PageHead title={screen.title} back={parent} actions={actions ?? null} />
      <SectionNav
        items={sections ?? screen.sections}
        currentId={currentSection ?? screen.screen_id}
      />
      <div className="confirmation-card panel panel-pad">
        <span className="icon-tile">
          <Icon name="shield-check" />
        </span>
        <h2>{screen.title}</h2>
        <Facts fields={fields} />
        <div className="form-actions">
          <ActionButton label="取消" action="back" onClick={onCancel} />
          <ActionButton
            label={screen.primary_action}
            action="confirm-action"
            primary
            onClick={onConfirm}
          />
        </div>
      </div>
    </>
  );
}

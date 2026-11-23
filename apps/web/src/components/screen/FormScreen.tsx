import type { ReactNode } from "react";
import { ActionButton } from "./Actions";
import { FieldControl } from "./FieldControl";
import { Icon } from "./Icon";
import { factText, Facts, Panel } from "./Panel";
import { PageHead } from "./PageHead";
import { RelatedRecords } from "./RelatedRecords";
import { SectionNav } from "./SectionNav";
import { moduleIconName } from "./catalog-constants";
import type {
  FieldEntry,
  FieldValue,
  ScreenDefinition,
  SectionItem,
} from "./types";

export interface FormScreenProps {
  screen: ScreenDefinition;
  parent?: SectionItem | undefined;
  actions?: ReactNode;
  sections?: SectionItem[] | undefined;
  currentSection?: string | undefined;
  fields: FieldEntry[];
  onFieldChange: (name: string, value: FieldValue) => void;
  onSubmit: () => void;
  onCancel: () => void;
  operator: string;
  updatedAt: string;
  objectTitle?: string | undefined;
  upload?: ReactNode;
  feedback?: ReactNode;
  submitting?: boolean;
  related?: SectionItem[] | undefined;
}

/**
 * 表单页，对应原型 `formPage()`（app.js:95）。
 * 左侧为 `#business-form`，右侧为当前对象与相关记录。
 */
export function FormScreen({
  screen,
  parent,
  actions,
  sections,
  currentSection,
  fields,
  onFieldChange,
  onSubmit,
  onCancel,
  operator,
  updatedAt,
  objectTitle,
  upload,
  feedback,
  submitting = false,
  related,
}: FormScreenProps) {
  const heading = objectTitle ?? screen.title;
  const objectLabel =
    objectTitle ??
    (fields.length > 0 ? factText(fields[0]!.value) : screen.title);
  return (
    <>
      <PageHead title={screen.title} back={parent} actions={actions ?? null} />
      <SectionNav
        items={sections ?? screen.sections}
        currentId={currentSection ?? screen.screen_id}
      />
      <div className="configuration">
        <section className="panel panel-pad">
          <form
            id="business-form"
            aria-busy={submitting || undefined}
            onSubmit={(event) => {
              event.preventDefault();
              onSubmit();
            }}
          >
            <h2 className="form-heading">{heading}</h2>
            <div className="form-grid">
              {fields.map((field, index) => (
                <FieldControl
                  key={field.name}
                  field={field}
                  index={index}
                  onChange={onFieldChange}
                />
              ))}
              {upload}
            </div>
            {feedback}
            <div className="form-actions">
              <ActionButton label="取消" action="back" onClick={onCancel} />
              <button
                type="submit"
                className="button primary"
                disabled={submitting}
              >
                {screen.primary_action}
              </button>
            </div>
          </form>
        </section>
        <aside>
          <Panel title="当前对象">
            <div className="context-object">
              <Icon name={moduleIconName(screen.screen_id ?? "")} />
              <strong>{objectLabel}</strong>
            </div>
            <Facts
              fields={{
                责任岗位: screen.role,
                操作人: operator,
                更新时间: updatedAt,
              }}
            />
          </Panel>
          <RelatedRecords items={related ?? []} />
        </aside>
      </div>
    </>
  );
}

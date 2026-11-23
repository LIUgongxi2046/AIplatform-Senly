import type { ReactNode } from "react";
import { useRef } from "react";
import { ActionButton, ActionLink } from "./Actions";
import { FieldControl } from "./FieldControl";
import { Icon } from "./Icon";
import { factText, Facts, Panel } from "./Panel";
import { PageHead } from "./PageHead";
import { RelatedRecords } from "./RelatedRecords";
import { SectionNav } from "./SectionNav";
import type { FieldEntry, ScreenDefinition, SectionItem } from "./types";

const DECISIONS = ["确认当前记录", "退回补充材料", "暂缓处理"];

function fieldText(fields: FieldEntry[], name: string) {
  const field = fields.find((entry) => entry.name === name);
  return field ? factText(field.value) : undefined;
}

export interface ReviewScreenProps {
  screen: ScreenDefinition;
  parent?: SectionItem | undefined;
  actions?: ReactNode;
  primaryHref?: string | undefined;
  sections?: SectionItem[] | undefined;
  currentSection?: string | undefined;
  fields: FieldEntry[];
  readOnly?: boolean | undefined;
  related?: SectionItem[] | undefined;
  documentSource: string;
  documentTag?: string | undefined;
  documentTitle?: string | undefined;
  onSubmit: (form: HTMLFormElement) => void;
}

/**
 * 复核页，对应原型 `reviewPage()`（app.js:102）。
 * 左侧为原始记录，右侧为核查结果；可写时追加复核意见表单。
 */
export function ReviewScreen({
  screen,
  parent,
  actions,
  primaryHref,
  sections,
  currentSection,
  fields,
  readOnly = false,
  related,
  documentSource,
  documentTag,
  documentTitle,
  onSubmit,
}: ReviewScreenProps) {
  const form = useRef<HTMLFormElement>(null);
  const tag =
    documentTag ??
    fieldText(fields, "材料版本") ??
    fieldText(fields, "版本") ??
    "业务记录";
  const title = documentTitle ?? screen.title;
  const editable = fields
    .map((field, index) => ({ field, index }))
    .filter(
      ({ field }) =>
        typeof field.value === "number" || Array.isArray(field.value),
    );
  const headAction =
    actions ??
    (readOnly ? (
      <ActionLink
        href={primaryHref ?? (parent ? `#${parent.id}` : "#")}
        label={screen.primary_action}
        kind="button primary"
      />
    ) : (
      <ActionButton
        label={screen.primary_action}
        action="review-submit"
        primary
        onClick={() => form.current?.requestSubmit()}
      />
    ));
  return (
    <>
      <PageHead title={screen.title} back={parent} actions={headAction} />
      <SectionNav
        items={sections ?? screen.sections}
        currentId={currentSection ?? screen.screen_id}
      />
      <div className="review-layout">
        <section>
          <Panel
            title={screen.screen_id?.startsWith("P") ? "授权资料" : "原始记录"}
          >
            <article className="document-paper">
              <span className="document-tag">{tag}</span>
              <h2>{title}</h2>
              <Facts fields={fields.slice(0, 5)} />
              <div className="document-source">
                <Icon name="file-text" />
                <span>{documentSource}</span>
              </div>
            </article>
          </Panel>
        </section>
        <section>
          <Panel title="核查结果">
            <Facts fields={fields} />
          </Panel>
          {readOnly ? (
            <RelatedRecords items={related ?? []} />
          ) : (
            <div className="section-space">
              <Panel title="复核意见">
                <form
                  id="review-form"
                  ref={form}
                  onSubmit={(event) => {
                    event.preventDefault();
                    onSubmit(event.currentTarget);
                  }}
                >
                  <div className="form-grid review-editable">
                    {editable.map(({ field, index }) => (
                      <FieldControl
                        key={field.name}
                        field={field}
                        index={index}
                      />
                    ))}
                  </div>
                  <label className="field">
                    处理决定
                    <select name="决定" defaultValue={DECISIONS[0]}>
                      {DECISIONS.map((decision) => (
                        <option key={decision}>{decision}</option>
                      ))}
                    </select>
                  </label>
                  <label className="field section-space">
                    处理依据
                    <textarea
                      name="依据"
                      rows={3}
                      required
                      placeholder="填写核查依据或补充事项"
                    />
                  </label>
                  <div className="review-checks">
                    <label>
                      <input type="checkbox" name="verified" required />{" "}
                      已核对当前对象、资料版本与授权范围
                    </label>
                  </div>
                  <div className="form-actions">
                    <button type="submit" className="button primary">
                      {screen.primary_action}
                    </button>
                  </div>
                </form>
              </Panel>
            </div>
          )}
        </section>
      </div>
    </>
  );
}

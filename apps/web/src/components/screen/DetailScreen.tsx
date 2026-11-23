import type { ReactNode } from "react";
import { PrimaryAction } from "./Actions";
import { Facts, Panel } from "./Panel";
import { PageHead } from "./PageHead";
import { RelatedRecords } from "./RelatedRecords";
import { SectionNav } from "./SectionNav";
import { Timeline } from "./Timeline";
import type {
  ActivityItem,
  FieldEntry,
  PhaseState,
  ScreenDefinition,
  SectionItem,
} from "./types";

export interface DetailScreenProps {
  screen: ScreenDefinition;
  parent?: SectionItem | undefined;
  actions?: ReactNode;
  primaryHref?: string | undefined;
  onPrimaryAction?: (() => void) | undefined;
  sections?: SectionItem[] | undefined;
  currentSection?: string | undefined;
  fields: FieldEntry[];
  document?: {
    tag: string;
    title: string;
    body: ReactNode;
  } | undefined;
  activity?: ActivityItem[] | undefined;
  related?: SectionItem[] | undefined;
  timeline?: PhaseState[] | undefined;
  timelineHref?: string | undefined;
}

/**
 * 详情页，对应原型 `detailPage()`（app.js:97）。
 * 正文与基本信息共用一个面板位，右侧为资料信息或处理记录，并追加相关记录。
 */
export function DetailScreen({
  screen,
  parent,
  actions,
  primaryHref,
  onPrimaryAction,
  sections,
  currentSection,
  fields,
  document,
  activity,
  related,
  timeline,
  timelineHref,
}: DetailScreenProps) {
  return (
    <>
      <PageHead
        title={screen.title}
        back={parent}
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
      <SectionNav
        items={sections ?? screen.sections}
        currentId={currentSection ?? screen.screen_id}
      />
      <div className="grid-two">
        <Panel title={document ? "正文" : "基本信息"}>
          {document ? (
            <article className="document-paper">
              <span className="document-tag">{document.tag}</span>
              <h2>{document.title}</h2>
              {document.body}
            </article>
          ) : (
            <Facts fields={fields} />
          )}
        </Panel>
        <aside>
          {document ? (
            <Panel title="资料信息">
              <Facts fields={fields} />
            </Panel>
          ) : (
            <Panel title="处理记录">
              <div className="activity">
                {(activity ?? []).map((item) => (
                  <div key={`${item.avatar}-${item.name}-${item.description}`}>
                    <span className="avatar">{item.avatar}</span>
                    <p>
                      <b>{item.name}</b>
                      <small>{item.description}</small>
                    </p>
                  </div>
                ))}
              </div>
            </Panel>
          )}
          <RelatedRecords items={related ?? []} />
        </aside>
      </div>
      {timeline && timeline.length > 0 ? (
        <div className="section-space">
          <Panel title="处理进度">
            <Timeline phases={timeline} recordHref={timelineHref} />
          </Panel>
        </div>
      ) : null}
    </>
  );
}

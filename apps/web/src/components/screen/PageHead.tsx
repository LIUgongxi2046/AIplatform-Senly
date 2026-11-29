import type { ReactNode } from "react";
import {useSectionHref} from "../../app/section-route";
import {ProjectDetailTabs} from "../../shell/ProjectTabs";
import { Icon } from "./Icon";
import type { SectionItem } from "./types";

/**
 * 页面标题区，对应原型 `head()`（app.js:46）。
 * `.actions` 始终输出，即使没有操作按钮。
 */
export function PageHead({
  title,
  back,
  actions,
  breadcrumb = [],
  backHref,
}: {
  title: string;
  back?: SectionItem | undefined;
  actions?: ReactNode;
  breadcrumb?: { id: string; label: string }[] | undefined;
  backHref?: string | undefined;
}) {
  const scopedHref = useSectionHref();
  return (
    <><div className="page-head">
      <div
        className={
          breadcrumb.length > 0
            ? "title-group heading-with-path"
            : "title-group"
        }
      >
        {backHref ? (
          <a
            className="nav7-back"
            href={backHref}
            aria-label="返回上一级或来源列表"
          >
            <Icon name="arrow-up" />
            <span>返回</span>
          </a>
        ) : back ? (
          <a
            href={scopedHref(back.href ?? `#${back.id}`)}
            className="back-link"
            aria-label={`返回${back.label}`}
          >
            <Icon name="arrow-up" />
          </a>
        ) : null}
        <h1>{title}</h1>
        {breadcrumb.length > 0 && (
          <nav
            className="page-breadcrumb nav7-breadcrumb"
            aria-label="页面层级"
          >
            {breadcrumb.map((item, index) => (
              <span key={item.id}>
                {index === breadcrumb.length - 1 ? (
                  <span aria-current="page">{item.label}</span>
                ) : (
                  <a href={scopedHref(`#${item.id}`)}>{item.label}</a>
                )}
                {index < breadcrumb.length - 1 && (
                  <span className="nav7-separator" aria-hidden="true">
                    /
                  </span>
                )}
              </span>
            ))}
          </nav>
        )}
      </div>
      <div className="actions">{actions}</div>
    </div><ProjectDetailTabs /></>
  );
}

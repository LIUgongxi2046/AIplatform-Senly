import type { ReactNode } from "react";
import {useSectionHref} from "../../app/section-route";

/** 原型 `link()`（app.js:11）。 */
export function ActionLink({
  href,
  label,
  kind = "button",
}: {
  href: string;
  label: ReactNode;
  kind?: "button" | "button primary" | "text-button" | "citation";
}) {
  const scopedHref = useSectionHref();
  return (
    <a className={kind} href={scopedHref(href)}>
      {label}
    </a>
  );
}

/**
 * 页面主操作。原型在 `primaryRoutes` 有目标时渲染链接，
 * 否则渲染 `data-action="primary"` 按钮（app.js:74、app.js:97）。
 */
export function PrimaryAction({
  label,
  href,
  onClick,
}: {
  label: string;
  href?: string | undefined;
  onClick?: (() => void) | undefined;
}) {
  if (href)
    return (
      <a className="button primary" href={href}>
        {label}
      </a>
    );
  return (
    <button
      type="button"
      className="button primary"
      data-action="primary"
      onClick={onClick}
    >
      {label}
    </button>
  );
}

/** 原型 `btn()`（app.js:12）。 */
export function ActionButton({
  label,
  action,
  primary = false,
  icon,
  onClick,
}: {
  label: ReactNode;
  action: string;
  primary?: boolean;
  icon?: ReactNode;
  onClick?: (() => void) | undefined;
}) {
  return (
    <button
      type="button"
      className={primary ? "button primary" : "button"}
      data-action={action}
      onClick={onClick}
    >
      {icon}
      {label}
    </button>
  );
}

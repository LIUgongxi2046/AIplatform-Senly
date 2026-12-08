import type { AriaAttributes, ReactNode } from "react";
import { Link, useInRouterContext } from "react-router";

const SCREEN_HASH_RE = /^#\/?([A-Z]\d{2})(?:\?([^#]*))?$/;

export function ScreenLink({
  href,
  className,
  children,
  "aria-label": ariaLabel,
  "aria-current": ariaCurrent,
}: {
  href: string;
  className?: string | undefined;
  children: ReactNode;
  "aria-label"?: string | undefined;
  "aria-current"?: AriaAttributes["aria-current"];
}) {
  const inRouter = useInRouterContext();
  const match = inRouter ? SCREEN_HASH_RE.exec(href) : null;
  if (match) {
    const [, screenId, search] = match;
    const to = `/${screenId}${search ? `?${search}` : ""}`;
    return (
      <Link
        className={className}
        to={to}
        aria-label={ariaLabel}
        aria-current={ariaCurrent}
      >
        {children}
      </Link>
    );
  }
  return (
    <a
      className={className}
      href={href}
      aria-label={ariaLabel}
      aria-current={ariaCurrent}
    >
      {children}
    </a>
  );
}

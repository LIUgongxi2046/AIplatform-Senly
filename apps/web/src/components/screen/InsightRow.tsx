import { Icon } from "./Icon";
import { ScreenLink } from "./ScreenLink";

/** 重点关注条目，对应原型 `reportPage()` 的 `.insight-row`（app.js:82）。 */
export function InsightRow({
  label,
  text,
  target,
  href,
}: {
  label: string;
  text: string;
  target?: string | undefined;
  href?: string | undefined;
}) {
  const link = href ?? (target ? `#${target}` : undefined);
  return (
    <div className="insight-row">
      <span className="icon-tile">
        <Icon name="chart-no-axes-combined" />
      </span>
      <div>
        <h3>{label}</h3>
        <p>{text}</p>
        {link ? (
          <ScreenLink className="text-button" href={link}>
            查看记录 →
          </ScreenLink>
        ) : null}
      </div>
    </div>
  );
}

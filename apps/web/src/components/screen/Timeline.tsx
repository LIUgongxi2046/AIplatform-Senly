import type { PhaseState } from "./types";
import { ScreenLink } from "./ScreenLink";

/**
 * 执行时间线，对应原型 `timeline()`（app.js:96）。
 * 有记录页面时追加 `.text-button` 记录链接。
 */
export function Timeline({
  phases,
  recordHref,
  recordLabel = "查看记录",
}: {
  phases: PhaseState[];
  recordHref?: string | undefined;
  recordLabel?: string;
}) {
  return (
    <ol className="timeline">
      {phases.map((phase, index) => {
        const href = phase.target ? `#${phase.target}` : recordHref;
        return (
          <li key={phase.id}>
            <span className="timeline-dot">{index + 1}</span>
            <div>
              <div className="timeline-title">
                <strong>{phase.label}</strong>
                <time>{phase.at}</time>
              </div>
              <p>{phase.description}</p>
              {href ? (
                <ScreenLink className="text-button" href={href}>
                  {recordLabel}
                </ScreenLink>
              ) : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

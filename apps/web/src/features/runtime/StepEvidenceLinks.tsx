import type { RunStepSpan } from "@senly/contracts/runtime";
import { routeHref } from "../../app/routes";

export function StepEvidenceLinks({
  run,
  step,
  spans,
  source,
}: {
  run: string;
  step: string;
  spans: RunStepSpan[];
  source: string;
}) {
  const references = spans.filter((item) => item.step_id === step);
  return references.length > 0 ? (
    <>
      {references.map((span) => (
        <a
          className="text-button"
          key={span.call_id}
          href={`#${routeHref("R06", new URLSearchParams({ run, step, span: span.span_id, return: source }))}`}
        >
          Span {span.span_id}
        </a>
      ))}
    </>
  ) : (
    <a
      className="text-button"
      href={`#${routeHref("R06", new URLSearchParams({ run, step, return: source }))}`}
    >
      展开节点详情
    </a>
  );
}

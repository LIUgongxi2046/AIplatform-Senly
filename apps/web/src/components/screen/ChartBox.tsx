import { useEffect, useRef } from "react";

export type ChartType = "line" | "bar" | "doughnut";

export type ChartDraw = (canvas: HTMLCanvasElement, data: unknown) => void;

/**
 * 图表容器，对应原型 `chart()`（app.js:19）与 `drawCharts()`（app.js:136）。
 * 只渲染结构与可访问属性；是否绘制由调用方通过 `draw` 与真实 `data` 决定，
 * 没有数据时不绘制任何图形。
 */
export function ChartBox({
  chartId,
  type = "line",
  ariaLabel,
  data,
  draw,
}: {
  chartId?: string | undefined;
  type?: ChartType | undefined;
  ariaLabel: string;
  data?: unknown;
  draw?: ChartDraw | undefined;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!draw || data === undefined || data === null) return;
    const node = canvas.current;
    if (!node) throw new Error("缺少图表画布");
    draw(node, data);
  }, [draw, data]);
  return (
    <div className="chart-box">
      <canvas
        ref={canvas}
        id={chartId}
        data-chart={type}
        role="img"
        aria-label={ariaLabel}
      />
    </div>
  );
}

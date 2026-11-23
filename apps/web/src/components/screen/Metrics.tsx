import { Icon } from "./Icon";
import type { MetricItem } from "./types";

export interface MetricsProps {
  items: MetricItem[];
}

/** 指标网格，对应原型 `metrics()`（app.js:16）。 */
export function Metrics({ items }: MetricsProps) {
  return (
    <div className="metric-grid">
      {items.map((item) => (
        <div className="metric" key={item.label}>
          <div className="metric-label">
            {item.icon ? <Icon name={item.icon} /> : null}
            {item.label}
          </div>
          <div className="metric-number">
            {item.value}
            {item.delta ? <small>{item.delta}</small> : null}
          </div>
        </div>
      ))}
    </div>
  );
}

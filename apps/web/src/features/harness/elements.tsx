import type { ReactNode } from "react";
import { StatusPanel } from "../../components/States";
import { icon } from "../../shell/ShellChrome";

const colors: Readonly<Record<string, string>> = {
  Active: "green", Allow: "green", Passed: "green", Published: "green",
  Ask: "amber", Canary: "amber", Pending: "amber", ReviewPending: "amber",
  Deny: "red", Failed: "red", CleanupFailed: "red", Rejected: "red", Cleaned: "green",
};

export function Pill({ value }: { value: string }) {
  return <span className={`pill ${colors[value] ?? ""}`}>{value}</span>;
}

export function Metric({ symbol, label, value, detail }: {
  symbol: string; label: string; value: ReactNode; detail: ReactNode;
}) {
  return <div className="metric">
    <div className="metric-label">{icon(symbol)}<span>{label}</span></div>
    <div className="metric-number">{value}<small>{detail}</small></div>
  </div>;
}

export function EmptyRow({ columns }: { columns: number }) {
  return <tr><td colSpan={columns}><StatusPanel state="empty" /></td></tr>;
}

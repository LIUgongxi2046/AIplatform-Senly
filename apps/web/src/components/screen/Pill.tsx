import type { PillTone, TableCell } from "./types";

const AMBER = /待|异常|错误|失败|差异|离线|缺|退回/;
const GREEN =
  /完成|正常|发布|通过|有效|启用|签收|送达|接收|在职|在线|运营|当前版本/;

/**
 * 原型 `pill()` 的颜色判定，来源 app.js:14。
 * 先判定 amber，再判定 green，其余为 blue。
 */
export function pillTone(value: string): PillTone {
  if (AMBER.test(value)) return "amber";
  if (GREEN.test(value)) return "green";
  return "blue";
}

/** 状态标签的完整 class，兼容原型 `pill()` 的输出。 */
export function pillClass(value: string) {
  return `pill ${pillTone(value)}`;
}

export interface PillProps {
  value: TableCell;
}

/** 状态标签，对应原型 `pill()`（app.js:14）。 */
export function Pill({ value }: PillProps) {
  const text = String(value);
  return <span className={`pill ${pillTone(text)}`}>{text}</span>;
}

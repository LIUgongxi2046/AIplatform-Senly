import { Icon } from "./Icon";
import { Facts } from "./Panel";
import type { FieldValue } from "./types";

const DANGER_ACTION = /停用|删除|退出|撤销|撤权|卸载|停止|取消/;

/** 原型 `confirm()` 的危险操作判定，来源 app.js:186。 */
export function isDangerAction(action: string) {
  return DANGER_ACTION.test(action);
}

/**
 * 确认弹窗内容，对应原型 `modal()` 与 `confirm()`（app.js:37、app.js:186）。
 * 挂载到现有对话框容器中使用。
 */
export function ConfirmationDialog({
  action,
  title,
  operator,
  scope,
  danger,
  fields,
  onCancel,
  onConfirm,
}: {
  action: string;
  title: string;
  operator: string;
  scope: string;
  danger?: boolean;
  fields?: Record<string, FieldValue> | undefined;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const isDanger = danger ?? isDangerAction(action);
  const heading = isDanger ? "确认操作" : "确认提交";
  return (
    <>
      <div className="dialog-head">
        <h2>{heading}</h2>
        <button
          type="button"
          className="icon-button"
          data-action="close"
          aria-label="关闭"
          onClick={onCancel}
        >
          <Icon name="x" />
        </button>
      </div>
      <p>
        {action}：{title}
      </p>
      <Facts fields={{ 操作人: operator, 范围: scope }} />
      <div className="form-actions">
        <button
          type="button"
          className="button"
          data-action="close"
          onClick={onCancel}
        >
          返回检查
        </button>
        <button
          type="button"
          className={isDanger ? "button danger" : "button primary"}
          data-confirm={JSON.stringify(fields ?? {})}
          onClick={onConfirm}
        >
          {isDanger ? "确认操作" : "确认提交"}
        </button>
      </div>
    </>
  );
}

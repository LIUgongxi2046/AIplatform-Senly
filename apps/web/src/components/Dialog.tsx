import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { createFocusTrap } from "focus-trap";

export function Dialog({
  title,
  children,
  close,
  closeLabel = "关闭窗口",
  closeDisabled = false,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
  closeLabel?: string;
  closeDisabled?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const trigger = document.activeElement;
    const dialog = ref.current;
    if (!dialog) throw new Error("缺少对话框容器");
    dialog.showModal();
    const focus = createFocusTrap(dialog, {
      escapeDeactivates: false,
      returnFocusOnDeactivate: false,
    });
    focus.activate();
    return () => {
      focus.deactivate();
      dialog.close();
      if (trigger instanceof HTMLElement)
        trigger.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          if (!closeDisabled) close();
        }
      }}
      onCancel={(event) => {
        event.preventDefault();
        if (!closeDisabled) close();
      }}
    >
      <div id="dialog-content">
        <div className="dialog-head">
          <h2>{title}</h2>
          <button
            type="button"
            className="icon-button"
            data-action="close"
            aria-label={closeLabel}
            onClick={close}
            disabled={closeDisabled}
          >
            <img
              src="/prototype/assets/icons/x.svg"
              alt=""
              width={18}
              height={18}
            />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

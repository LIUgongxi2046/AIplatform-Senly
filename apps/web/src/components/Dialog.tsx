import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { createFocusTrap } from "focus-trap";

export function Dialog({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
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
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
    >
      <h2>{title}</h2>
      {children}
      <button type="button" onClick={close}>
        关闭窗口
      </button>
    </dialog>
  );
}

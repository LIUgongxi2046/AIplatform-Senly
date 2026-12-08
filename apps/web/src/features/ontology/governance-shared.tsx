import { useEffect, useRef, type ReactNode } from "react";

export function GovernanceDialog({ title, onClose, children }: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const element = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = element.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return <dialog ref={element} onCancel={onClose} aria-label={title} className="panel">
    <div className="panel-pad">
      <div className="panel-head">
        <h2>{title}</h2>
        <button className="button" type="button" onClick={onClose}>关闭</button>
      </div>
      {children}
    </div>
  </dialog>;
}

export function GovernanceEmpty({ children }: { children: ReactNode }) {
  return <div className="status-panel" role="status"><p>{children}</p></div>;
}

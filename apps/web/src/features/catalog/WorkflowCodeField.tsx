import { useEffect, useRef, useState } from "react";
import type { PrototypeEditors } from "./workflow-diagram";

export function WorkflowCodeField({
  initial,
  editable,
  editors,
}: {
  initial: string;
  editable: boolean;
  editors: PrototypeEditors | undefined;
}) {
  const element = useRef<HTMLDivElement>(null);
  const current = useRef(initial);
  const [value, setValue] = useState(initial);
  const canEdit = editable && !!editors;

  useEffect(() => {
    if (!element.current || !canEdit || !editors) return;
    const editor = editors.code(
      element.current,
      current.current,
      "javascript",
      (updated) => {
        current.current = updated;
        setValue(updated);
      },
    );
    return () => editor.destroy();
  }, [canEdit, editors]);

  return (
    <div className="field">
      <span>代码</span>
      {canEdit ? (
        <div className="node-code-editor" ref={element} />
      ) : (
        <textarea aria-label="代码" readOnly rows={4} value={value} />
      )}
      <input type="hidden" name="parameter-代码" value={value} />
    </div>
  );
}

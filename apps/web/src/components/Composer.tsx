import { useRef, useState } from "react";

export function shouldSend(
  event: { key: string; shiftKey: boolean; isComposing: boolean },
  composing: boolean,
) {
  return (
    event.key === "Enter" && !event.shiftKey && !event.isComposing && !composing
  );
}

export function Composer({
  submit,
  disabled,
  maxLength,
}: {
  submit: (text: string) => Promise<void>;
  disabled: boolean;
  maxLength: number | null;
}) {
  const composing = useRef(false);
  const inFlight = useRef(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const send = async () => {
    if (inFlight.current || disabled || maxLength === null || !text.trim())
      return;
    inFlight.current = true;
    setBusy(true);
    setError(null);
    await submit(text).then(
      () => {
        setText("");
      },
      (failure: unknown) => {
        setError(failure);
      },
    );
    inFlight.current = false;
    setBusy(false);
  };
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
    >
      <label htmlFor="message-input">任务内容</label>
      <textarea
        id="message-input"
        value={text}
        disabled={disabled || busy || maxLength === null}
        maxLength={maxLength ?? undefined}
        onChange={(event) => {
          setText(event.target.value);
          setError(null);
        }}
        onCompositionStart={() => {
          composing.current = true;
        }}
        onCompositionEnd={() => {
          composing.current = false;
        }}
        onKeyDown={(event) => {
          if (shouldSend(event.nativeEvent, composing.current)) {
            event.preventDefault();
            void send();
          }
        }}
      />
      <button
        type="submit"
        disabled={disabled || busy || maxLength === null || !text.trim()}
      >
        发送任务
      </button>
      {maxLength === null && <p role="status">尚未取得输入限制</p>}
      {error !== null && (
        <p role="alert">
          {error instanceof Error ? error.message : "发送失败"}
        </p>
      )}
    </form>
  );
}

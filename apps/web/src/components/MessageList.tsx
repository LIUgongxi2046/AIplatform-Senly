import { useLayoutEffect, useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import type { ResourceValue } from "../lib/run-stream";
import { MarkdownView } from "./MarkdownView";

export function MessageList({ messages }: { messages: ResourceValue[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const list = useVirtualizer({
    count: messages.length,
    getScrollElement: () => ref.current,
    estimateSize: () => 180,
    overscan: 4,
    getItemKey: (index) => messages[index]!.pointer.object_id,
  });
  list.shouldAdjustScrollPositionOnItemSizeChange = (item) =>
    atBottom.current || item.start < (list.scrollOffset ?? 0);
  useLayoutEffect(() => {
    if (atBottom.current && messages.length)
      list.scrollToIndex(messages.length - 1, { align: "end" });
  }, [messages, list]);
  return (
    <div
      className="messages"
      tabIndex={0}
      ref={ref}
      aria-label="任务消息"
      onScroll={() => {
        const element = ref.current!;
        atBottom.current =
          element.scrollHeight - element.scrollTop - element.clientHeight < 40;
      }}
    >
      <div
        style={{
          height: list.getTotalSize(),
          position: "relative",
          width: "100%",
        }}
      >
        {list.getVirtualItems().map((item) => {
          const message = messages[item.index]!.message!;
          return (
            <article
              key={item.key}
              data-index={item.index}
              ref={list.measureElement}
              style={{
                position: "absolute",
                top: 0,
                left: 0,
                width: "100%",
                transform: `translateY(${item.start}px)`,
              }}
            >
              <MarkdownView
                text={message.text}
                verified={message.result.verified}
              />
              <p>
                {message.result.status === "Completed"
                  ? "内容核验完成"
                  : "内容尚未完成"}
              </p>
            </article>
          );
        })}
      </div>
    </div>
  );
}

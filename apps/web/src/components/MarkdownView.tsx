import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";

export function safeLink(value: string) {
  if (!URL.canParse(value, "https://senly.invalid/")) return "";
  const url = new URL(value, "https://senly.invalid/");
  return ["https:", "http:"].includes(url.protocol) ? value : "";
}

export function MarkdownView({
  text,
  verified,
  label,
}: {
  text: string;
  verified?: boolean;
  label?: string;
}) {
  return (
    <section aria-label={label ?? (verified ? "已核验内容" : "尚未完成内容")}>
      <ReactMarkdown
        skipHtml
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeSanitize]}
        urlTransform={safeLink}
        components={{
          table: ({ children }) => <div className="markdown-table"><table>{children}</table></div>,
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
              <span className="sr-only">，在新窗口打开</span>
            </a>
          ),
          img: () => <span>图像需要通过当前授权读取</span>,
        }}
      >
        {text}
      </ReactMarkdown>
    </section>
  );
}

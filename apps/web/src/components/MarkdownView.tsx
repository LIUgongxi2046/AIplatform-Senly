import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";

export function safeLink(value: string) {
  const url = new URL(value, "https://senly.invalid/");
  return ["https:", "http:"].includes(url.protocol) ? value : "";
}

export function MarkdownView({
  text,
  verified,
}: {
  text: string;
  verified: boolean;
}) {
  return (
    <section aria-label={verified ? "已核验内容" : "尚未完成内容"}>
      <ReactMarkdown
        skipHtml
        rehypePlugins={[rehypeSanitize]}
        urlTransform={safeLink}
        components={{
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

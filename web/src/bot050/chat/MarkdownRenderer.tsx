/**
 * Markdown renderer for chat content.
 *
 * Built on react-markdown@9 + remark-gfm@4. Safe by default — react-markdown
 * never uses dangerouslySetInnerHTML, and we don't enable rehype-raw, so any
 * embedded HTML in the model's output is rendered as plain text rather than
 * executed. No XSS surface even if the model is prompt-injected.
 *
 * Why a wrapper component (vs. using ReactMarkdown directly at call sites):
 *   - Centralizes the `components` overrides so chat bubbles get consistent
 *     styling without each call site re-declaring overrides
 *   - Provides a `tone` prop so we can flip palettes for user vs. assistant
 *     bubbles (user bubbles are dark-on-violet; assistant are light bg)
 */

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { sanitizeHref } from "../../lib/safeHref";

interface MarkdownRendererProps {
  text: string;
  /** "user" => light text on violet bg; "assistant" => dark text on neutral bg. */
  tone?: "user" | "assistant";
}

export function MarkdownRenderer({ text, tone = "assistant" }: MarkdownRendererProps) {
  const isDark = tone === "user";
  const codeBg = isDark ? "bg-violet-800/60" : "bg-slate-200 dark:bg-slate-700";
  const codeText = isDark ? "text-violet-100" : "text-slate-800 dark:text-slate-100";
  const linkColor = isDark
    ? "text-violet-100 underline decoration-violet-300"
    : "text-violet-700 underline dark:text-violet-300";
  const blockquoteBorder = isDark
    ? "border-violet-300/50"
    : "border-slate-300 dark:border-slate-600";

  return (
    <div className="markdown-body text-sm leading-relaxed">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          // Inline code vs. fenced code block: react-markdown passes the
          // same `code` component for both. The `className` carries
          // language metadata for fenced blocks (e.g. "language-python");
          // inline code has no className.
          code: ({ className, children, ...rest }) => {
            const isFenced =
              typeof className === "string" && className.startsWith("language-");
            if (isFenced) {
              // Fenced blocks render as <pre><code>; react-markdown wraps
              // them automatically when we don't override `pre`. Style the
              // <code> here to inherit the pre's padding.
              return (
                <code
                  className={`block whitespace-pre overflow-x-auto rounded bg-slate-900 px-2 py-1.5 text-[12px] text-slate-100 ${className}`}
                  {...rest}
                >
                  {children}
                </code>
              );
            }
            return (
              <code
                className={`rounded ${codeBg} px-1 py-0.5 text-[12px] font-mono ${codeText}`}
                {...rest}
              >
                {children}
              </code>
            );
          },
          pre: ({ children }) => (
            // Wrap fenced blocks in a non-styled pre — the inner code
            // node carries the visual treatment so we don't double-style.
            <pre className="my-1.5 overflow-x-auto">{children}</pre>
          ),
          p: ({ children }) => (
            <p className="my-1 whitespace-pre-wrap">{children}</p>
          ),
          ul: ({ children }) => (
            <ul className="my-1 ml-4 list-disc space-y-0.5">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="my-1 ml-4 list-decimal space-y-0.5">{children}</ol>
          ),
          li: ({ children }) => <li className="leading-relaxed">{children}</li>,
          h1: ({ children }) => (
            <h1 className="my-2 text-base font-semibold">{children}</h1>
          ),
          h2: ({ children }) => (
            <h2 className="my-1.5 text-sm font-semibold">{children}</h2>
          ),
          h3: ({ children }) => (
            <h3 className="my-1 text-sm font-medium">{children}</h3>
          ),
          a: ({ children, href }) => {
            const safe = sanitizeHref(href);
            if (!safe) {
              return <span className={linkColor}>{children}</span>;
            }
            return (
              <a
                href={safe}
                target="_blank"
                rel="noreferrer noopener"
                className={linkColor}
              >
                {children}
              </a>
            );
          },
          blockquote: ({ children }) => (
            <blockquote
              className={`my-1.5 border-l-2 pl-2 italic opacity-80 ${blockquoteBorder}`}
            >
              {children}
            </blockquote>
          ),
          table: ({ children }) => (
            <div className="my-1.5 overflow-x-auto">
              <table className="border-collapse text-[12px]">{children}</table>
            </div>
          ),
          th: ({ children }) => (
            <th
              className={`border px-2 py-0.5 text-left font-semibold ${
                isDark
                  ? "border-violet-300/40"
                  : "border-slate-300 dark:border-slate-600"
              }`}
            >
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td
              className={`border px-2 py-0.5 ${
                isDark
                  ? "border-violet-300/40"
                  : "border-slate-300 dark:border-slate-600"
              }`}
            >
              {children}
            </td>
          ),
          hr: () => (
            <hr
              className={`my-2 ${
                isDark
                  ? "border-violet-300/30"
                  : "border-slate-300 dark:border-slate-700"
              }`}
            />
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}

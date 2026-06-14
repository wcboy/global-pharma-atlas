/**
 * MessageMarkdown — render assistant text with GitHub-flavored markdown,
 * KaTeX math, and rehype-highlight code blocks.
 *
 * Streaming-friendly: re-renders on each `source` change, but `useMemo`
 * caches the parsed AST so unrelated state (tool calls, thinking) won't
 * trigger a reparse. KaTeX errors are non-fatal — `strict: "ignore"`
 * keeps half-typed `$$E=` formulas from blowing up mid-stream.
 *
 * NB: `rehype-raw` is intentionally NOT enabled. Model output cannot
 * inject HTML/script; raw `<` becomes literal text.
 */
import { useMemo } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";
import "katex/dist/katex.min.css";
import "highlight.js/styles/github.css";

interface Props {
  source: string;
  streaming?: boolean;
  className?: string;
}

const REMARK_PLUGINS = [remarkGfm, remarkMath];
const REHYPE_PLUGINS: Array<unknown> = [
  [rehypeKatex, { strict: "ignore", throwOnError: false }],
  [rehypeHighlight, { detect: true, ignoreMissing: true }],
];

export function MessageMarkdown({
  source,
  streaming = false,
  className = "",
}: Props) {
  const rendered = useMemo(
    () => (
      <ReactMarkdown
        remarkPlugins={REMARK_PLUGINS}
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        rehypePlugins={REHYPE_PLUGINS as any}
        components={{
          h1: ({ children }) => (
            <h1 className="font-headline text-xl italic font-medium mt-4 mb-2 text-[#31332c]">
              {children}
            </h1>
          ),
          h2: ({ children }) => (
            <h2 className="font-headline text-lg italic font-medium mt-3 mb-2 text-[#31332c]">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="font-headline text-base italic font-medium mt-3 mb-1.5 text-[#31332c]">
              {children}
            </h3>
          ),
          h4: ({ children }) => (
            <h4 className="font-headline text-[15px] italic font-medium mt-2 mb-1 text-[#31332c]">
              {children}
            </h4>
          ),
          p: ({ children }) => <p className="my-2 leading-relaxed">{children}</p>,
          a: ({ href, children }) => (
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="text-blue-700 underline underline-offset-2 decoration-blue-700/40 hover:decoration-blue-700"
            >
              {children}
            </a>
          ),
          code: ({ className: codeClass, children, ...rest }) => {
            // react-markdown@9 dropped the `inline` prop; we differentiate
            // by language class (block code gets `language-xxx` from
            // rehype-highlight, inline code has no class).
            if (codeClass) {
              return (
                <code className={`${codeClass} font-mono text-[12.5px]`} {...rest}>
                  {children}
                </code>
              );
            }
            return (
              <code className="px-1 py-0.5 rounded bg-[#FDFCF7]/80 font-mono text-[12.5px] text-[#31332c]">
                {children}
              </code>
            );
          },
          pre: ({ children }) => (
            <pre className="my-3 p-3 rounded-lg bg-[#FDFCF7]/85 overflow-x-auto text-[12.5px] leading-snug border border-[#b1b3a9]/20">
              {children}
            </pre>
          ),
          ul: ({ children }) => (
            <ul className="list-disc list-outside ml-5 my-2 space-y-0.5">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="list-decimal list-outside ml-5 my-2 space-y-0.5">{children}</ol>
          ),
          li: ({ children }) => <li className="leading-relaxed">{children}</li>,
          blockquote: ({ children }) => (
            <blockquote className="border-l-2 border-[#565e71]/40 pl-3 my-2 text-[#565e71] italic">
              {children}
            </blockquote>
          ),
          table: ({ children }) => (
            <div className="overflow-x-auto my-3">
              <table className="min-w-full text-[12.5px] border-collapse">{children}</table>
            </div>
          ),
          th: ({ children }) => (
            <th className="px-2 py-1.5 border border-[#b1b3a9]/30 bg-white/60 font-medium text-left">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="px-2 py-1.5 border border-[#b1b3a9]/30 align-top">{children}</td>
          ),
          hr: () => <hr className="my-4 border-[#b1b3a9]/30" />,
          strong: ({ children }) => (
            <strong className="font-medium text-[#31332c]">{children}</strong>
          ),
          em: ({ children }) => <em className="italic">{children}</em>,
        }}
      >
        {source}
      </ReactMarkdown>
    ),
    [source],
  );

  return (
    <div
      className={`bot100-md font-body text-[14px] text-[#31332c] ${className}`}
    >
      {rendered}
      {streaming && !source.endsWith("\n") && (
        <span className="inline-block w-1.5 h-4 bg-[#565e71]/50 ml-0.5 align-middle animate-pulse" />
      )}
    </div>
  );
}

import React, { useState } from 'react';
import ReactMarkdown, { Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Check, Copy } from 'lucide-react';
import { copyToClipboard } from '../../utils/clipboard';

interface MarkdownContentProps {
  content: string;
}

const SAFE_URL_PROTOCOLS = new Set(['http:', 'https:', 'mailto:']);

export function sanitizeMarkdownUrl(rawUrl: string): string {
  const trimmed = rawUrl.trim();
  if (!trimmed) return '';
  if (trimmed.startsWith('#') || trimmed.startsWith('/')) {
    return trimmed;
  }
  try {
    const parsed = new URL(trimmed, 'https://example.invalid');
    if (parsed.origin === 'https://example.invalid' && !/^[a-zA-Z][a-zA-Z\d+\-.]*:/.test(trimmed)) {
      return trimmed;
    }
    return SAFE_URL_PROTOCOLS.has(parsed.protocol) ? trimmed : '';
  } catch {
    return '';
  }
}

function extractText(node: React.ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(extractText).join('');
  if (React.isValidElement<{ children?: React.ReactNode }>(node)) {
    return extractText(node.props.children);
  }
  return '';
}

const CodeBlock: React.FC<{ children?: React.ReactNode }> = ({ children }) => {
  const [copied, setCopied] = useState(false);

  let language = '';
  if (React.isValidElement<{ className?: string }>(children)) {
    const match = /language-([a-zA-Z0-9_-]+)/.exec(children.props.className || '');
    if (match) language = match[1];
  }

  const handleCopy = async () => {
    const raw = extractText(children).replace(/\n$/, '');
    const ok = await copyToClipboard(raw);
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    }
  };

  return (
    <div className="my-2 overflow-hidden rounded-[8px] border border-[#d9d9dd] dark:border-white/15 bg-[#f7f6f2] dark:bg-[#111115]">
      <div className="flex items-center justify-between gap-2 border-b border-[#e5e7eb] dark:border-white/10 px-3 py-1.5">
        <span className="font-mono text-[10px] uppercase tracking-[0.04em] text-[#555562] dark:text-[#b4b4c0]">
          {language || 'code'}
        </span>
        <button
          type="button"
          onClick={handleCopy}
          aria-label={copied ? 'Code copied' : 'Copy code block'}
          className="inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[10px] font-medium text-[#212121] dark:text-[#e5e7eb] hover:bg-[#eeece7] dark:hover:bg-white/10 transition-colors"
        >
          {copied ? (
            <>
              <Check className="w-3 h-3 text-[#003c33] dark:text-[#edfce9]" />
              <span>Copied</span>
            </>
          ) : (
            <>
              <Copy className="w-3 h-3" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-[11px] leading-relaxed text-[#17171c] dark:text-[#f2f2f2]">
        {children}
      </pre>
    </div>
  );
};

const MARKDOWN_COMPONENTS: Components = {
  h1: ({ children }) => (
    <h3 className="mt-3 mb-1.5 font-display text-[15px] font-medium leading-snug text-[#17171c] dark:text-white first:mt-0">
      {children}
    </h3>
  ),
  h2: ({ children }) => (
    <h4 className="mt-3 mb-1.5 font-display text-[14px] font-medium leading-snug text-[#17171c] dark:text-white first:mt-0">
      {children}
    </h4>
  ),
  h3: ({ children }) => (
    <h5 className="mt-2.5 mb-1 text-[13px] font-semibold leading-snug text-[#17171c] dark:text-white first:mt-0">
      {children}
    </h5>
  ),
  h4: ({ children }) => (
    <h6 className="mt-2 mb-1 text-xs font-semibold leading-snug text-[#17171c] dark:text-white first:mt-0">
      {children}
    </h6>
  ),
  p: ({ children }) => <p className="my-1.5 first:mt-0 last:mb-0">{children}</p>,
  ul: ({ children }) => (
    <ul className="my-1.5 list-disc space-y-1 pl-5 first:mt-0 last:mb-0">{children}</ul>
  ),
  ol: ({ children }) => (
    <ol className="my-1.5 list-decimal space-y-1 pl-5 first:mt-0 last:mb-0">{children}</ol>
  ),
  li: ({ children }) => <li className="leading-relaxed">{children}</li>,
  blockquote: ({ children }) => (
    <blockquote className="my-2 border-l-2 border-[#003c33] dark:border-[#edfce9]/60 pl-3 text-[#4a4a55] dark:text-[#d9d9dd] italic">
      {children}
    </blockquote>
  ),
  hr: () => <hr className="my-3 border-[#e5e7eb] dark:border-white/15" />,
  a: ({ href, children }) => {
    const safeHref = href ? sanitizeMarkdownUrl(href) : '';
    if (!safeHref) {
      return <span>{children}</span>;
    }
    return (
      <a
        href={safeHref}
        target="_blank"
        rel="noopener noreferrer"
        className="font-medium text-[#1863dc] dark:text-[#9dc0f6] underline decoration-[#1863dc]/60 dark:decoration-[#9dc0f6]/60 hover:decoration-[#1863dc] dark:hover:decoration-[#9dc0f6] break-all"
      >
        {children}
      </a>
    );
  },
  code: ({ className, children }) => {
    const isBlock = Boolean(className?.includes('language-'));
    if (isBlock) {
      return <code className={className}>{children}</code>;
    }
    return (
      <code className="rounded-[4px] bg-[#eeece7] dark:bg-white/10 px-1 py-0.5 font-mono text-[11px] text-[#17171c] dark:text-[#edfce9] break-words">
        {children}
      </code>
    );
  },
  pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
  table: ({ children }) => (
    <div className="my-2 overflow-x-auto rounded-[8px] border border-[#d9d9dd] dark:border-white/15">
      <table className="w-full min-w-[260px] border-collapse text-left text-[11px]">{children}</table>
    </div>
  ),
  thead: ({ children }) => (
    <thead className="bg-[#eeece7]/70 dark:bg-[#111115] text-[#17171c] dark:text-white">
      {children}
    </thead>
  ),
  th: ({ children }) => (
    <th className="border-b border-[#d9d9dd] dark:border-white/15 px-2.5 py-1.5 font-semibold whitespace-nowrap">
      {children}
    </th>
  ),
  td: ({ children }) => (
    <td className="border-b border-[#e5e7eb] dark:border-white/10 px-2.5 py-1.5 align-top last:border-b-0">
      {children}
    </td>
  ),
};

export const MarkdownContent: React.FC<MarkdownContentProps> = ({ content }) => (
  <div className="min-w-0 break-words leading-[1.55] text-xs">
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      urlTransform={sanitizeMarkdownUrl}
      components={MARKDOWN_COMPONENTS}
    >
      {content}
    </ReactMarkdown>
  </div>
);

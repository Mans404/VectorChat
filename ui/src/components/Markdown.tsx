import type { CSSProperties, ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import type { Components } from 'react-markdown'
import rehypeSanitize from 'rehype-sanitize'
import remarkGfm from 'remark-gfm'

/**
 * The answer, rendered as markdown.
 *
 * The text comes from a model, so it is treated as untrusted:
 * - react-markdown parses CommonMark plus the GFM extensions the model actually writes (tables, strikethrough,
 *   task lists, bare links). Raw HTML is never parsed into elements, and there is no rehype-raw.
 * - rehype-sanitize runs on the tree first, with its GitHub-flavoured default schema: script/style tags,
 *   event handlers and javascript: URLs are gone before anything reaches the DOM.
 * - Every link opens in a new tab with rel="noopener noreferrer".
 *
 * Direction is decided per block from that block's own first strong character (dir="auto"), never inherited
 * from the page: an Arabic answer on the English UI reads right, and a paragraph of English inside an Arabic
 * answer does too. Code is the exception: it is forced to LTR and isolated, because bidi mirroring rewrites
 * the order of `a = (b)` and makes the code wrong. A table takes its direction from its own header row, so
 * an English table inside an Arabic answer keeps its column order.
 */

function alignStyle(align?: string): CSSProperties | undefined {
  if (align === 'left' || align === 'right' || align === 'center') {
    return { textAlign: align as CSSProperties['textAlign'] }
  }
  return undefined
}

function heading(level: 1 | 2 | 3 | 4 | 5 | 6) {
  const Tag = `h${level}` as const
  return function Heading({ children }: { children?: ReactNode }) {
    return <Tag dir="auto">{children}</Tag>
  }
}

const components: Components = {
  a: ({ href, title, children }) => (
    <a href={href} title={title} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ),
  p: ({ children }) => <p dir="auto">{children}</p>,
  h1: heading(1),
  h2: heading(2),
  h3: heading(3),
  h4: heading(4),
  h5: heading(5),
  h6: heading(6),
  ul: ({ children }) => <ul dir="auto">{children}</ul>,
  ol: ({ start, children }) => (
    <ol dir="auto" start={start}>
      {children}
    </ol>
  ),
  blockquote: ({ children }) => <blockquote dir="auto">{children}</blockquote>,
  // a fenced block: LTR, isolated, and scrolled inside its own box instead of stretching the card
  pre: ({ children }) => <pre dir="ltr">{children}</pre>,
  code: ({ className, children }) => (
    <code className={className} dir="ltr">
      {children}
    </code>
  ),
  table: ({ children }) => (
    <div className="md-table" dir="auto" tabIndex={0}>
      <table>{children}</table>
    </div>
  ),
  th: ({ align, children }) => <th style={alignStyle(align)}>{children}</th>,
  td: ({ align, children }) => <td style={alignStyle(align)}>{children}</td>,
  img: ({ src, alt }) => <img src={src} alt={alt ?? ''} loading="lazy" />,
}

export default function Markdown({ text }: { text: string }) {
  return (
    <div className="md" dir="auto">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeSanitize]}
        components={components}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
}

import { Component, memo, startTransition, useEffect, useMemo, useState, type ComponentProps, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import rehypeRaw from 'rehype-raw'
import rehypeSanitize, { defaultSchema } from 'rehype-sanitize'
import remarkGfm from 'remark-gfm'
import { ImageOff } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { post } from './api'

// Raw HTML is parsed first and cleaned last, so nothing in a document can run.
const schema = { ...defaultSchema, tagNames: [...(defaultSchema.tagNames ?? []), 'u', 'mark'] }
const rehype: ComponentProps<typeof ReactMarkdown>['rehypePlugins'] = [rehypeRaw, [rehypeSanitize, schema]]
const remark: ComponentProps<typeof ReactMarkdown>['remarkPlugins'] = [remarkGfm]
const ROWS = 250

type Chunk = { key: number; text: string; page: number | null }

/** Cut a document into parts that can be drawn one after another. */
export function split(source: string): Chunk[] {
  const chunks: Chunk[] = []
  let lines: string[] = [], page: number | null = null, fence = ''
  const push = () => {
    const text = lines.join('\n')
    if (text.trim() || page !== null) chunks.push({ key: chunks.length, text, page })
    lines = []
    page = null
  }
  for (const line of source.split('\n')) {
    const mark = /^\s*(`{3,}|~{3,})/.exec(line)?.[1]
    if (fence) {
      lines.push(line)
      if (mark && mark[0] === fence[0] && mark.length >= fence.length && !line.trim().slice(mark.length)) fence = ''
      continue
    }
    const marker = /^<!-- page (\d+) -->\s*$/.exec(line)
    if (marker) {
      push()
      page = Number(marker[1])
      continue
    }
    if (mark) fence = mark
    const blank = lines.length > 0 && !lines[lines.length - 1].trim()
    const plain = /^(#{1,6} |\||[^\s>*+\-\d<])/.test(line)
    if (blank && plain && (/^#{1,6} /.test(line) || line.startsWith('|') || lines.length > 40)) push()
    lines.push(line)
  }
  push()
  return chunks
}

// Lists and quotes inside each other this often are not written by people, and would freeze the window.
const DEEP = /^[ \t]{200,}(?:[-*+]|\d{1,9}[.)])[ \t]|^[ \t]*(?:(?:>|(?:[*+-]|\d{1,9}[.)])[ \t])[ \t]*){100,}[^\s>*+-]/m

/** Shows the plain text when a part cannot be drawn, so that the rest of the window stays. */
class Safe extends Component<{ text: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    return this.state.failed ? <pre className="md-plain">{this.props.text}</pre> : this.props.children
  }
}

type PartProps = { chunk: Chunk; components: Components; full: boolean; find: string; onRows?: () => void }

const Part = memo(function Part({ chunk, components, full, find, onRows }: PartProps) {
  const [rows, setRows] = useState(full ? Infinity : ROWS)
  const lines = useMemo(() => {
    const all = chunk.text.trim().split('\n')
    return all.length > ROWS + 50 && all.every((l) => l.startsWith('|')) ? all : null
  }, [chunk.text])
  const deep = useMemo(() => DEEP.test(chunk.text), [chunk.text])
  const left = lines ? lines.length - 2 - rows : 0
  // Rows that are not drawn yet still count when the user searches.
  const hidden = useMemo(() => {
    const want = find.replace(/\s+/g, ' ').trim().toLowerCase()
    if (!lines || left <= 0 || !want) return []
    return lines.flatMap((l, i) => (i >= rows + 2 && l.replaceAll('\\', '').toLowerCase().includes(want) ? [i] : []))
  }, [lines, left, rows, find])
  useEffect(() => { if (rows !== ROWS) onRows?.() }, [rows, onRows])
  return (
    <div className="md-part" data-page={chunk.page ?? undefined}>
      {deep ? <pre className="md-plain">{chunk.text}</pre> : (
        <Safe key={chunk.text} text={chunk.text}>
          <ReactMarkdown remarkPlugins={remark} rehypePlugins={rehype} components={components}>
            {lines ? lines.slice(0, rows + 2).join('\n') : chunk.text}
          </ReactMarkdown>
        </Safe>
      )}
      {left > 0 && (
        <p className="md-more" data-hidden={hidden.length || undefined}>
          <Button variant="secondary" size="sm" onClick={() => setRows(rows + ROWS * 4)}>
            Show {Math.min(left, ROWS * 4).toLocaleString('en')} more rows
          </Button>
          <span>{left.toLocaleString('en')} rows left</span>
          {hidden.length > 0 && <Button variant="ghost" size="sm" data-next-match onClick={() => setRows(hidden[0] - 1 + ROWS)}>Go to the next match</Button>}
        </p>
      )}
    </div>
  )
})

/** Shows Markdown. `onDrawn` is called whenever more of a long document is on the page. */
export function Markdown({ text, base, onDrawn, find = '', full = false }: {
  text: string; base: string; onDrawn?: () => void; find?: string; full?: boolean
}) {
  const chunks = useMemo(() => split(text), [text])
  const [count, setCount] = useState(full ? Infinity : 12)
  const complete = count >= chunks.length

  useEffect(() => {
    onDrawn?.()
    if (complete) return
    const timer = setTimeout(() => startTransition(() => setCount((n) => n + 24)), 16)
    return () => clearTimeout(timer)
  }, [count, complete, chunks, onDrawn])

  const components = useMemo<Components>(() => ({
    a: ({ node: _, href = '', children, ...rest }) => (
      <a {...rest} href={href} onClick={(e) => {
        e.preventDefault()
        if (href.startsWith('#')) document.getElementById(decodeURIComponent(href.slice(1)))?.scrollIntoView()
        else if (/^(https?|mailto):/i.test(href)) void post('/api/open', { what: 'link', url: href })
      }}>{children}</a>
    ),
    img: ({ node: _, src = '', alt = '' }) => {
      if (!src || /^[a-z][a-z+.-]*:|^\/\//i.test(String(src)))
        return <span className="md-no-image"><ImageOff size={14} aria-hidden />{alt || 'Picture from the web'} (not loaded)</span>
      return <img src={base + src} alt={alt} loading="lazy" />
    },
    table: ({ node: _, ...rest }) => <div className="md-table" tabIndex={0} role="region" aria-label="Table"><table {...rest} /></div>,
  }), [base])

  return (
    <div className="md">
      {chunks.slice(0, count).map((chunk) => <Part key={chunk.key} chunk={chunk} components={components} full={full} find={find} onRows={onDrawn} />)}
    </div>
  )
}

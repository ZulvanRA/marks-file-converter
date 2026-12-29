import { useDeferredValue, useEffect, useRef, useState, type RefObject } from 'react'
import { ArrowDown, ArrowUp, Search, X } from 'lucide-react'
import { IconButton } from '@/components/ui/icon-button-clean'
import { get, type PageHit, type Shown } from './api'
import { findRanges } from './find'

/** The words to find. `wanted` comes from the search in all documents. */
export function useQuery(wanted?: string) {
  const [query, setQuery] = useState<string | null>(wanted ?? null)
  const field = useRef<HTMLInputElement>(null)
  const search = useDeferredValue(query)
  useEffect(() => { if (wanted) setQuery(wanted) }, [wanted])
  const open = () => { setQuery((q) => q ?? ''); requestAnimationFrame(() => { field.current?.focus(); field.current?.select() }) }
  // The search in all documents also finds words that are apart. Then each word counts.
  return { query, setQuery, field, open, search, loose: !!wanted && search === wanted }
}
type Query = ReturnType<typeof useQuery>
export type Finder = { at: number; count: number; note?: string; step: (by: number) => void }

/** Finds text on the page itself. `drawn` changes whenever the text does. */
export function useTextFind({ search, loose }: Query, article: RefObject<HTMLElement | null>, drawn: unknown, jump?: () => void): Finder {
  const [hits, setHits] = useState<{ ranges: Range[]; at: number; hidden: number }>({ ranges: [], at: 0, hidden: 0 })
  useEffect(() => {
    if (!('highlights' in CSS)) return
    CSS.highlights.delete('find'); CSS.highlights.delete('find-now')
    const ranges = search && article.current ? findRanges(article.current, search, loose) : []
    if (ranges.length) CSS.highlights.set('find', new Highlight(...ranges))
    let hidden = 0
    if (search) article.current?.querySelectorAll<HTMLElement>('.md-more[data-hidden]').forEach((el) => { hidden += Number(el.dataset.hidden) })
    setHits((h) => ({ ranges, hidden, at: Math.min(h.at, Math.max(ranges.length - 1, 0)) }))
  }, [search, loose, drawn, article])
  useEffect(() => { setHits((h) => ({ ...h, at: 0 })) }, [search])
  useEffect(() => {
    const range = hits.ranges[hits.at]
    if (!range || !('highlights' in CSS)) return
    CSS.highlights.set('find-now', new Highlight(range))
    const box = range.getBoundingClientRect(), pane = article.current?.getBoundingClientRect()
    if (pane && (box.top < pane.top + 60 || box.bottom > pane.bottom - 60)) {
      jump?.()
      article.current?.scrollBy({ top: box.top - pane.top - pane.height / 3 })
    }
  }, [hits]) // eslint-disable-line react-hooks/exhaustive-deps
  const step = (by: number) => {
    const more = by > 0 && hits.at >= hits.ranges.length - 1 && article.current?.querySelector<HTMLElement>('[data-next-match]')
    if (more) {
      if (hits.ranges.length) setHits({ ...hits, at: hits.at + 1 })      // it exists once the rows are drawn
      more.click()
    } else if (hits.ranges.length) setHits({ ...hits, at: (hits.at + by + hits.ranges.length) % hits.ranges.length })
  }
  return { at: hits.ranges.length ? hits.at + 1 : 0, count: hits.ranges.length + hits.hidden, step }
}

/** Finds text in the pages of a PDF, which are pictures here. */
export function usePageFind({ search, loose }: Query, shown: Shown | null, pane: RefObject<HTMLElement | null>): Finder & { hits: PageHit[] } {
  const [found, setFound] = useState<{ hits: PageHit[]; text: boolean }>({ hits: [], text: true })
  const [at, setAt] = useState(0)
  const key = shown?.kind === 'pages' ? shown.key : ''
  useEffect(() => {
    setAt(0)
    if (!key || !search?.trim()) return setFound({ hits: [], text: true })
    let live = true
    const timer = setTimeout(() => {
      get<typeof found>('/api/page-find', { key, q: search, ...(loose ? { words: '1' } : {}) }).then((d) => live && setFound(d)).catch(() => {})
    }, 180)
    return () => { live = false; clearTimeout(timer) }
  }, [key, search, loose])
  useEffect(() => {
    if (found.hits.length) pane.current?.querySelector(`[data-hit="${at}"]`)?.scrollIntoView({ block: 'center' })
  }, [found, at, pane])
  const n = found.hits.length
  return { hits: found.hits, at: n ? at + 1 : 0, count: n, note: found.text ? undefined : 'A scan, no text', step: (by) => { if (n) setAt((at + by + n) % n) } }
}

export function FindBar({ words, finder, side }: { words: Query; finder: Finder; side?: boolean }) {
  const { query, setQuery, field } = words
  if (query === null) return null
  return (
    <div className="find" role="search" data-side={side || undefined}>
      <Search size={15} aria-hidden />
      <input ref={field} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find in document" aria-label="Find in document" spellCheck={false}
        onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); finder.step(e.shiftKey ? -1 : 1) } }} />
      <span aria-live="polite">{query.trim() ? finder.count ? `${finder.at} of ${finder.count.toLocaleString('en')}` : finder.note ?? 'No matches' : ''}</span>
      <IconButton size="sm" label="Previous match" icon={<ArrowUp size={15} />} onClick={() => finder.step(-1)} />
      <IconButton size="sm" label="Next match" icon={<ArrowDown size={15} />} onClick={() => finder.step(1)} />
      <IconButton size="sm" label="Close find" icon={<X size={15} />} onClick={() => setQuery(null)} />
    </div>
  )
}

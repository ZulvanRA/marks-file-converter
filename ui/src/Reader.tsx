import { useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, Check, ClipboardCopy, Ellipsis, PanelRight, Search, Share, Star, X } from 'lucide-react'
import { Badge } from '@/components/ui/badge-clean'
import { Button } from '@/components/ui/button-clean'
import { AlertDialog } from '@/components/ui/dialog-clean'
import { DropdownMenu } from '@/components/ui/dropdown-menu-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from '@/components/ui/resizable-clean'
import { SegmentedControl } from '@/components/ui/segmented-control-clean'
import { Skeleton } from '@/components/ui/skeleton-clean'
import { Tooltip } from '@/components/ui/tooltip-clean'
import { useActions } from './actions'
import { ApiError, errorText, get, plural, post, type Mark, type ReviewItem } from './api'
import { findRanges } from './find'
import { Markdown } from './Markdown'
import { Mascot } from './Mascot'
import { Original } from './Original'
import { useToast } from './Toasts'

type Mode = 'read' | 'compare' | 'edit'
type Heading = { level: number; text: string; el: HTMLElement }
const WITHOUT_PAGES = /^<!-- page \d+ -->\n*/gm

export function Reader({ id, find }: { id: string; find?: string }) {
  const { state, go, ask, refresh, favorite, guard } = useActions()
  const toast = useToast()
  const [mark, setMark] = useState<Mark | null>(null)
  const [problem, setProblem] = useState('')
  const [mode, setMode] = useState<Mode>('read')
  const [draft, setDraft] = useState('')
  const [beside, setBeside] = useState<'original' | 'preview'>('original')
  const [panel, setPanel] = useState(() => innerWidth > 1120)
  const [tab, setTab] = useState<'contents' | 'review'>('contents')
  const [headings, setHeadings] = useState<Heading[]>([])
  const [near, setNear] = useState(0)
  const [query, setQuery] = useState<string | null>(null)
  const [hits, setHits] = useState<{ ranges: Range[]; at: number; hidden: number }>({ ranges: [], at: 0, hidden: 0 })
  const [drawn, setDrawn] = useState(0)
  const [leaving, setLeaving] = useState<(() => void) | null>(null)
  const [saving, setSaving] = useState(false)
  const article = useRef<HTMLDivElement>(null)
  const original = useRef<HTMLDivElement>(null)
  const field = useRef<HTMLInputElement>(null)
  const active = useRef<'text' | 'original'>('text')
  const wanted = useRef<number | null>(null)
  const side = panel && mode !== 'edit'
  const dirty = mode === 'edit' && !!mark && draft !== mark.text
  const summary = state.marks.find((m) => m.id === id)

  // ---- opening. The file may also change on disk or by a new conversion.
  const load = useCallback(async () => {
    try {
      const next = await get<Mark>('/api/mark', { id })
      setMark(next)
      setProblem('')
      return next
    } catch (e) { setProblem(errorText(e)) }
  }, [id])
  useEffect(() => {
    let live = true
    setMark(null); setMode('read'); setHeadings([]); setQuery(find ?? null)
    void load().then((m) => {
      if (!live || !m) return
      setTab(m.toReview ? 'review' : 'contents')
      void post('/api/mark/opened', { id }).then(refresh).catch(() => {})
    })
    return () => { live = false }
  }, [id, load]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (find) setQuery(find) }, [find])
  const stamp = summary?.modified
  useEffect(() => { if (stamp && !dirty) void load() }, [stamp]) // eslint-disable-line react-hooks/exhaustive-deps

  // ---- unsaved text
  useEffect(() => {
    guard.current = (next) => {
      if (!dirty) return false
      setLeaving(() => next)
      return true
    }
    return () => { guard.current = null }
  }, [dirty, guard])
  const save = async () => {
    if (!mark || !dirty) return true
    setSaving(true)
    try {
      const { version } = await post<{ version: string }>('/api/mark/save', { id, text: draft, version: mark.version })
      setMark({ ...mark, text: draft, version, corrected: true })
      toast('Saved')
      void refresh()
      return true
    } catch (e) {
      toast(e instanceof ApiError && e.status === 409 ? `${e.message} Copy your text, then open the document again.` : errorText(e), 'danger')
      return false
    } finally { setSaving(false) }
  }
  const change = (next: Mode) => {
    const run = () => {
      if (next === 'edit' && mark) { setDraft(mark.text); setBeside(mark.original ? 'original' : 'preview') }
      setMode(next)
    }
    if (dirty) setLeaving(() => run)
    else run()
  }

  // ---- contents and search inside the document
  const onDrawn = useCallback(() => {
    const found = [...(article.current?.querySelectorAll<HTMLElement>('.md h1,.md h2,.md h3,.md h4') ?? [])]
    setHeadings(found.map((el) => ({ level: Number(el.tagName[1]), text: el.textContent ?? '', el })).filter((h) => h.text.trim()))
    setDrawn((n) => n + 1)
  }, [])
  const search = useDeferredValue(query)
  useEffect(() => {
    if (!('highlights' in CSS)) return
    CSS.highlights.delete('find'); CSS.highlights.delete('find-now')
    const ranges = search && article.current ? findRanges(article.current, search) : []
    if (ranges.length) CSS.highlights.set('find', new Highlight(...ranges))
    let hidden = 0
    if (search) article.current?.querySelectorAll<HTMLElement>('.md-more[data-hidden]').forEach((el) => { hidden += Number(el.dataset.hidden) })
    setHits((h) => ({ ranges, hidden, at: Math.min(h.at, Math.max(ranges.length - 1, 0)) }))
  }, [search, drawn, mode, mark?.version])
  useEffect(() => { setHits((h) => ({ ...h, at: 0 })) }, [search])
  useEffect(() => {
    const range = hits.ranges[hits.at]
    if (!range || !('highlights' in CSS)) return
    CSS.highlights.set('find-now', new Highlight(range))
    const box = range.getBoundingClientRect(), pane = article.current?.getBoundingClientRect()
    if (pane && (box.top < pane.top + 60 || box.bottom > pane.bottom - 60)) {
      active.current = 'text'
      article.current?.scrollBy({ top: box.top - pane.top - pane.height / 3 })
    }
  }, [hits])
  const step = (by: number) => {
    const more = by > 0 && hits.at >= hits.ranges.length - 1 && article.current?.querySelector<HTMLElement>('[data-next-match]')
    if (more) {
      if (hits.ranges.length) setHits({ ...hits, at: hits.at + 1 })      // it exists once the rows are drawn
      more.click()
    } else if (hits.ranges.length) setHits({ ...hits, at: (hits.at + by + hits.ranges.length) % hits.ranges.length })
  }
  const openFind = () => { setQuery((q) => q ?? ''); requestAnimationFrame(() => { field.current?.focus(); field.current?.select() }) }

  // ---- the text and the original follow each other by page
  const pageAt = (pane: HTMLElement) => {
    const line = pane.getBoundingClientRect().top + pane.clientHeight * 0.35
    let page = 1
    for (const el of pane.querySelectorAll<HTMLElement>('[data-page]')) {
      if (el.getBoundingClientRect().top > line) break
      page = Number(el.dataset.page)
    }
    return page
  }
  const showPage = (pane: HTMLElement | null, page: number) => {
    const el = pane?.querySelector<HTMLElement>(`[data-page="${page}"]`)
    if (pane && el) pane.scrollTo({ top: pane.scrollTop + el.getBoundingClientRect().top - pane.getBoundingClientRect().top - 12 })
  }
  const last = useRef(1)
  const onScroll = (from: 'text' | 'original') => () => {
    const pane = from === 'text' ? article.current : original.current
    if (!pane) return
    if (from === 'text') {
      const line = pane.getBoundingClientRect().top + 90
      let now = 0
      headings.forEach((h, i) => { if (h.el.getBoundingClientRect().top <= line) now = i })
      setNear(now)
    }
    if (mode !== 'compare' || active.current !== from) return
    const page = pageAt(pane)
    if (page !== last.current) {
      last.current = page
      showPage(from === 'text' ? original.current : article.current, page)
    }
  }
  const goToReview = (item: ReviewItem) => {
    if (!mark?.original || !item.page) return
    wanted.current = item.page
    if (mode === 'read') change('compare')
    else jump()
  }
  const jump = useCallback(() => {
    const page = wanted.current
    if (!page) return
    showPage(article.current, page)
    showPage(original.current, page)
    last.current = page
    if (original.current?.querySelector(`[data-page="${page}"]`)) wanted.current = null
  }, [])
  useEffect(() => {
    if (!wanted.current) return
    const timer = setInterval(jump, 150)            // the pages of the original load after the pane opens
    const stop = setTimeout(() => { clearInterval(timer); wanted.current = null }, 4000)
    return () => { clearInterval(timer); clearTimeout(stop) }
  }, [mode, jump])

  const review = async (item: number | null, value: boolean) => {
    if (!mark) return
    const reviews = mark.reviews.map((r) => (item === null || r.id === item ? { ...r, reviewed: value } : r))
    setMark({ ...mark, reviews, toReview: reviews.filter((r) => !r.reviewed).length })
    try { await post('/api/mark/reviewed', { id, item, value }); await refresh() } catch (e) { toast(errorText(e), 'danger'); void load() }
  }

  // ---- getting it out
  const clean = useMemo(() => (mark ? mark.text.replace(WITHOUT_PAGES, '') : ''), [mark])
  const size = useMemo(() => ({ words: clean.split(/\s+/).filter(Boolean).length, tokens: Math.ceil(clean.length / 4) }), [clean])
  const copy = async () => {
    try { await navigator.clipboard.writeText(clean); toast('Markdown copied') } catch { toast('The text could not be copied. Try again.', 'danger') }
  }
  const save_as = async (kind: 'html' | 'pdf') => {
    if (!mark) return
    try {
      // Drawn once more in full: the page itself may still hide rows of a long table.
      const { renderToStaticMarkup } = await import('react-dom/server')
      const body = new DOMParser().parseFromString(renderToStaticMarkup(<Markdown full text={mark.text} folder={mark.folder} />), 'text/html').body
      body.querySelectorAll('.md-no-image').forEach((el) => el.remove())
      const { saved } = await post<{ saved: string | null }>('/api/export', { id, kind, html: body.innerHTML })
      if (saved) toast(`Saved as ${saved.split(/[\\/]/).pop()}`)
    } catch (e) { toast(errorText(e), 'danger') }
  }

  const keys = useRef<(e: KeyboardEvent) => void>(() => {})
  keys.current = (e) => {
    if (document.querySelector('dialog[open]')) return
    const key = e.key.toLowerCase()
    if (e.ctrlKey && key === 'f') { e.preventDefault(); if (mode !== 'edit') openFind() }
    if (e.ctrlKey && key === 's') { e.preventDefault(); void save() }
    if (e.ctrlKey && key === 'e') { e.preventDefault(); change(mode === 'edit' ? 'read' : 'edit') }
    if (key === 'escape' && query !== null) setQuery(null)
  }
  useEffect(() => {
    const listen = (e: KeyboardEvent) => keys.current(e)
    addEventListener('keydown', listen)
    return () => removeEventListener('keydown', listen)
  }, [])

  if (problem) return <div className="nothing"><Mascot size={112} mood="sad" /><h2>This document cannot be opened</h2><p>{problem}</p><Button onClick={() => go({ name: 'home' })}>Go to Home</Button></div>
  if (!mark) return <div className="reader-wait"><Skeleton /><Skeleton /><Skeleton /></div>

  const text = (value: string) => (
    <div className="article" ref={article} data-size={state.settings.textSize} onScroll={onScroll('text')} tabIndex={0} role="region" aria-label="Document"
      onPointerEnter={() => { active.current = 'text' }} onFocus={() => { active.current = 'text' }}>
      <Markdown key={`${id}${mode === 'edit'}`} text={value} folder={mark.folder} onDrawn={onDrawn} find={search ?? ''} />
    </div>
  )
  const paper = (
    <div className="pane" onPointerEnter={() => { active.current = 'original' }} onFocus={() => { active.current = 'original' }} onScrollCapture={onScroll('original')}>
      <Original mark={mark} pane={original} />
    </div>
  )
  return (
    <div className="reader">
      <header className="reader-head">
        <div className="reader-title">
          <button type="button" onClick={() => go({ name: 'folder', folder: mark.folder })}>{mark.folder ? mark.folder.split('/').join(' / ') : 'Library'}</button>
          <h1 title={mark.name}>{mark.name}</h1>
        </div>
        <SegmentedControl<Mode> aria-label="View" value={mode} onChange={change}
          options={[{ value: 'read', label: 'Read' }, { value: 'compare', label: 'Compare', disabled: !mark.original }, { value: 'edit', label: 'Edit' }]} />
        <div className="reader-tools">
          {mode === 'edit' ? <>
            <Button variant="secondary" onClick={() => change('read')}>{dirty ? 'Cancel' : 'Close'}</Button>
            <Button onClick={save} loading={saving} disabled={!dirty}>Save</Button>
          </> : <>
            <Tooltip content="Find in document" shortcut="Ctrl F"><IconButton label="Find in document" icon={<Search size={16} />} onClick={openFind} /></Tooltip>
            <IconButton label={summary?.favorite ? 'Remove from favorites' : 'Add to favorites'} pressed={!!summary?.favorite} className={summary?.favorite ? 'is-favorite' : ''}
              icon={<Star size={16} fill={summary?.favorite ? 'currentColor' : 'none'} />} onClick={() => summary && favorite(summary)} />
            <DropdownMenu align="end" aria-label="Save as" trigger={({ triggerProps }) => <IconButton label="Save as" icon={<Share size={16} />} {...triggerProps} />}
              items={[{ label: 'Save as web page', onSelect: () => void save_as('html') }, { label: 'Save as PDF', onSelect: () => void save_as('pdf') }]} />
            <DropdownMenu align="end" aria-label="More actions" trigger={({ triggerProps }) => <IconButton label="More actions" icon={<Ellipsis size={16} />} {...triggerProps} />}
              items={[
                { label: 'Rename', onSelect: () => ask({ kind: 'rename', mark }) },
                { label: 'Move to folder', onSelect: () => ask({ kind: 'move', mark }) },
                { label: 'Convert again', disabled: !mark.original, onSelect: () => ask({ kind: 'again', mark }) },
                { label: 'Open original', disabled: !mark.original, divider: true, onSelect: () => void post('/api/open', { what: 'original', id }).catch((e) => toast(errorText(e), 'danger')) },
                { label: 'Show in File Explorer', onSelect: () => void post('/api/open', { what: 'folder', id }).catch((e) => toast(errorText(e), 'danger')) },
                { label: 'Delete', danger: true, divider: true, onSelect: () => ask({ kind: 'delete', mark }) },
              ]} />
            <IconButton label={panel ? 'Hide side panel' : 'Show side panel'} pressed={panel} icon={<PanelRight size={16} />} onClick={() => setPanel(!panel)} />
            <Button icon={<ClipboardCopy size={15} />} onClick={copy}>Copy Markdown</Button>
          </>}
        </div>
      </header>
      {query !== null && mode !== 'edit' && (
        <div className="find" role="search" data-side={side || undefined}>
          <Search size={15} aria-hidden />
          <input ref={field} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find in document" aria-label="Find in document" spellCheck={false}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); step(e.shiftKey ? -1 : 1) } }} />
          <span aria-live="polite">{query.trim() ? (hits.ranges.length + hits.hidden ? `${hits.ranges.length ? hits.at + 1 : 0} of ${(hits.ranges.length + hits.hidden).toLocaleString('en')}` : 'No matches') : ''}</span>
          <IconButton size="sm" label="Previous match" icon={<ArrowUp size={15} />} onClick={() => step(-1)} />
          <IconButton size="sm" label="Next match" icon={<ArrowDown size={15} />} onClick={() => step(1)} />
          <IconButton size="sm" label="Close find" icon={<X size={15} />} onClick={() => setQuery(null)} />
        </div>
      )}
      <div className="reader-body">
        {mode === 'read' ? text(mark.text) : (
          <ResizablePanelGroup key={mode} className="split">
            <ResizablePanel defaultSize={50} minSize={25}>
              {mode === 'compare' ? paper : (
                <div className="pane">
                  <textarea className="editor" aria-label="Markdown" value={draft} spellCheck={false} autoFocus onChange={(e) => setDraft(e.target.value)} />
                </div>)}
            </ResizablePanel>
            <ResizableHandle withHandle aria-label="Resize" />
            <ResizablePanel defaultSize={50} minSize={25}>
              {mode === 'compare' ? text(mark.text) : (
                <div className="pane">
                  {mark.original && <div className="beside"><SegmentedControl size="sm" aria-label="Show beside the text" value={beside} onChange={setBeside}
                    options={[{ value: 'original', label: 'Original' }, { value: 'preview', label: 'Preview' }]} /></div>}
                  {beside === 'preview' || !mark.original ? <Preview render={text} value={draft} /> : paper}
                </div>)}
            </ResizablePanel>
          </ResizablePanelGroup>
        )}
        {side && (
          <aside className="side">
            {mark.reviews.length > 0 && <SegmentedControl size="sm" fullWidth aria-label="Side panel" value={tab} onChange={setTab}
              options={[{ value: 'contents', label: 'Contents' }, { value: 'review', label: 'Review', count: mark.toReview || undefined }]} />}
            {tab === 'review' && mark.reviews.length ? (
              <div className="reviews">
                <ul>{mark.reviews.map((r) => (
                  <li key={r.id} data-reviewed={r.reviewed || undefined}>
                    <p>{r.message}</p>
                    {r.lines.length > 0 && !r.reviewed && <div className="unsure"><span>Marks was not sure about:</span>
                      {r.lines.slice(0, 6).map((l, i) => <button type="button" key={i} title="Find this in the document" onClick={() => setQuery(l)}>{l}</button>)}
                      {r.lines.length > 6 && <span>and {r.lines.length - 6} more</span>}</div>}
                    <div className="review-actions">
                      {r.page && mark.original && <Button size="sm" variant="secondary" onClick={() => goToReview(r)}>Compare</Button>}
                      <Button size="sm" variant="ghost" icon={r.reviewed ? undefined : <Check size={14} />} onClick={() => review(r.id, !r.reviewed)}>
                        {r.reviewed ? 'Mark as not reviewed' : 'Mark as reviewed'}</Button>
                    </div>
                  </li>))}</ul>
                {mark.toReview > 1 && <Button size="sm" variant="secondary" onClick={() => review(null, true)}>Mark all as reviewed</Button>}
              </div>
            ) : (
              <nav className="contents" aria-label="Contents">
                {headings.length ? headings.map((h, i) => (
                  <button type="button" key={i} style={{ paddingInlineStart: 10 + (h.level - 1) * 12 }} aria-current={i === near ? 'location' : undefined}
                    onClick={() => { active.current = 'text'; h.el.scrollIntoView({ block: 'start' }) }}>{h.text}</button>)) : <p>This document has no headings.</p>}
              </nav>)}
            <footer>
              <span>{plural(size.words, 'word')}</span>
              <Tooltip content="An estimate of how much of an AI model's context this text uses" side="top"><span tabIndex={0}>About {size.tokens.toLocaleString('en')} tokens</span></Tooltip>
              {mark.corrected && <Badge tone="info">Corrected by you</Badge>}
            </footer>
          </aside>)}
      </div>
      {leaving && <AlertDialog open danger title="Discard your changes?" description="You have changes that are not saved yet." confirmLabel="Discard changes" cancelLabel="Keep editing"
        onConfirm={() => { const next = leaving; setLeaving(null); setDraft(mark.text); guard.current = null; next() }} onOpenChange={(o) => !o && setLeaving(null)} />}
    </div>
  )
}

/** The preview follows the typing without slowing it down. */
function Preview({ render, value }: { render: (text: string) => React.ReactNode; value: string }) {
  return render(useDeferredValue(value))
}

import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { ALargeSmall, ArrowRightLeft, Ellipsis, ExternalLink, ScanText, Search } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { DropdownMenu, type DropdownMenuItem } from '@/components/ui/dropdown-menu-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { Tooltip } from '@/components/ui/tooltip-clean'
import { useActions } from './actions'
import { canCompress } from './Compress'
import { iconType } from './Home'
import { errorText, get, post, TARGET_NAMES, withoutPages, type Mark, type PageHit, type Shown, type Target, type TextSize } from './api'
import { FindBar, usePageFind, useQuery, useTextFind } from './FindBar'
import { Markdown } from './Markdown'
import { Mascot, toneOf, TypeIcon } from './Mascot'
import { PageList } from './PageList'
import { PageText } from './PageText'
import { isPicture } from './Scan'
import { useToast } from './Toasts'
import { PageImage, WaitingPage, WaitingText } from './Waiting'

const slow = /^(doc|rtf|odt|ppt|odp)/

function useShown(query: Record<string, string> | null) {
  const [shown, setShown] = useState<Shown | null>(null)
  const key = query && new URLSearchParams(query).toString()
  useEffect(() => {
    let live = true
    setShown(null)
    if (!key) return
    get<Shown>(`/api/view?${key}`).then((d) => live && setShown(d))
      .catch((e) => live && setShown({ kind: 'none', message: errorText(e) }))
    return () => { live = false }
  }, [key])
  return shown
}

type PagesProps = { shown: Extract<Shown, { kind: 'pages' }>; pane?: RefObject<HTMLDivElement | null>; label: string; hits?: PageHit[]; at?: number }
const Pages = ({ shown, pane, label, hits = [], at = -1 }: PagesProps) => (
  <div className="original" ref={pane} tabIndex={0} role="region" aria-label={label}>
    <PageList sizes={shown.pages} keep={hits[at]?.page} page={(i) => { const [w, h] = shown.pages[i]; return (
      <figure key={i} data-page={i + 1}>
        <div className="page-sheet">
          <PageImage size={[w, h]} alt={`Page ${i + 1}`} src={`/page?key=${shown.key}&n=${i + 1}&w=1500`} />
          {hits.map((hit, n) => hit.page === i + 1 && <span key={n} className="page-hit" data-hit={n} data-now={n === at || undefined}
            style={{ left: `${hit.at[0] * 100}%`, top: `${hit.at[1] * 100}%`, width: `${hit.at[2] * 100}%`, height: `${hit.at[3] * 100}%` }} />)}
          <PageText id={shown.key} page={i + 1} ratio={h / w} />
        </div>
        {shown.pages.length > 1 && <figcaption>{i + 1}</figcaption>}
      </figure>
    ) }} />
  </div>
)

const Waiting = ({ type }: { type: string }) => (
  <WaitingPage note={slow.test(type) ? 'Opening with Microsoft Office. This can take a few seconds.' : undefined} />
)

const SIZES: [TextSize, string][] = [['small', 'Small'], ['medium', 'Medium'], ['large', 'Large']]

/** The text size, on the document itself. The same setting for all documents. */
export function TextSizeMenu() {
  const { state, set } = useActions()
  return <DropdownMenu align="end" title="Text size" width={160} trigger={({ triggerProps }) => <IconButton label="Text size" icon={<ALargeSmall size={18} />} {...triggerProps} />}
    items={SIZES.map(([value, label]) => ({ label, checked: state.settings.textSize === value, keepOpen: true, onSelect: () => set({ textSize: value }) }))} />
}

/** The Original beside its Markdown. */
export function Original({ mark, pane }: { mark: Mark; pane: RefObject<HTMLDivElement | null> }) {
  const toast = useToast()
  const shown = useShown(mark.original ? { original: mark.id } : null)
  const type = mark.original?.split('.').pop() ?? ''
  if (!mark.original)
    return <div className="original-none"><Mascot size={84} /><p>This document was not converted by Marks, so there is no original to compare.</p></div>
  if (!shown) return <Waiting type={type} />
  if (shown.kind === 'pages') return <Pages shown={shown} pane={pane} label="Original document" />
  return (
    <div className="original-none">
      <Mascot size={84} tone={toneOf(type)} />
      <p>{(shown.kind === 'none' && shown.message) || `Marks cannot show ${type.toUpperCase()} files here. Open the original in its own app to compare.`}</p>
      <Button variant="secondary" icon={<ExternalLink size={15} />}
        onClick={() => post('/api/open', { what: 'original', id: mark.id }).catch((e) => toast(errorText(e), 'danger'))}>Open original</Button>
    </div>
  )
}

/** Menu entries that turn a document into the types it can become. */
export function useTargets() {
  const { state, convert, compress } = useActions()
  return (root: string, path: string, type: string): DropdownMenuItem[] => [
    ...(Object.keys(TARGET_NAMES) as Target[]).filter((t) => state.targets[t].includes(`.${type}`) && !(t === 'markdown' && !root && type === 'md'))
      .map((t) => ({ label: `Turn into ${TARGET_NAMES[t]}`, logo: <TypeIcon type={iconType(t)} size={18} />, onSelect: () => convert(root, path, t) })),
    ...(canCompress(path) ? [{ label: 'Compress', logo: <TypeIcon type="compress" size={18} />, divider: true, onSelect: () => compress(root, path) }] : []),
  ]
}

/** A document that is not a Mark: in the Library, or in a folder the user looks into. */
export function FileView({ root, path, find }: { root: string; path: string; find?: string }) {
  const { state, go, ask, refresh, readPicture } = useActions()
  const toast = useToast()
  const targets = useTargets()
  const shown = useShown({ root, path })
  const scroller = useRef<HTMLDivElement>(null)
  const parts = path.split('/')
  const file = parts.pop()!
  const type = file.split('.').pop()!.toLowerCase()
  const folder = parts.join('/')
  const top = root ? state.views.find((v) => v.root === root)?.name ?? 'Folder' : 'Library'
  const mark = root ? undefined : state.marks.find((m) => m.id === path)
  const words = useQuery(find)
  const pages = useRef<HTMLDivElement>(null)
  const [drawn, setDrawn] = useState(0)
  const onDrawn = useCallback(() => setDrawn((n) => n + 1), [])
  const inText = useTextFind(words, scroller, drawn)
  const inPages = usePageFind(words, shown, pages)
  const findable = shown?.kind === 'markdown' || (shown?.kind === 'pages' && !isPicture(file))
  useEffect(() => { if (!root) void post('/api/mark/opened', { id: path }).then(refresh).catch(() => {}) }, [root, path]) // eslint-disable-line react-hooks/exhaustive-deps
  const keys = useRef<(e: KeyboardEvent) => void>(() => {})
  keys.current = (e) => {
    if (document.querySelector('dialog[open]')) return
    if (e.ctrlKey && e.key.toLowerCase() === 'f') { e.preventDefault(); if (findable) words.open() }
    if (e.key === 'Escape') words.setQuery(null)
  }
  useEffect(() => {
    const listen = (e: KeyboardEvent) => keys.current(e)
    addEventListener('keydown', listen)
    return () => removeEventListener('keydown', listen)
  }, [])
  const open = (what: 'file' | 'folder') => void post('/api/open', { what, root, path }).catch((e) => toast(errorText(e), 'danger'))
  return (
    <div className="reader">
      <header className="reader-head file-head">
        <TypeIcon type={type} size={32} />
        <div className="reader-title">
          <button type="button" onClick={() => go(root ? { name: 'outside', root, path: folder } : { name: 'folder', folder })}>{[top, ...parts].join(' / ')}</button>
          <h1 title={file}>{file}</h1>
        </div>
        <div className="reader-tools">
          {shown?.kind === 'markdown' && <TextSizeMenu />}
          {findable && <Tooltip content="Find in document" shortcut="Ctrl F"><IconButton label="Find in document" icon={<Search size={16} />} onClick={words.open} /></Tooltip>}
          <DropdownMenu align="end" aria-label="More actions" trigger={({ triggerProps }) => <IconButton label="More actions" icon={<Ellipsis size={16} />} {...triggerProps} />}
            items={[
              { label: 'Open in its own app', onSelect: () => open('file') },
              { label: 'Show in File Explorer', onSelect: () => open('folder') },
              ...(mark ? [
                { label: 'Rename', divider: true, onSelect: () => ask({ kind: 'rename', mark }) },
                { label: 'Move to folder', onSelect: () => ask({ kind: 'move', mark }) },
                { label: 'Delete', danger: true, divider: true, onSelect: () => ask({ kind: 'delete', mark }) },
              ] : []),
            ]} />
          {isPicture(file) && <Button variant="secondary" icon={<ScanText size={15} />} onClick={() => readPicture(root, path)}>Copy text</Button>}
          <DropdownMenu align="end" aria-label="Turn into" items={targets(root, path, type)}
            trigger={({ triggerProps }) => <Button icon={<ArrowRightLeft size={15} />} {...triggerProps}>Turn into</Button>} />
        </div>
      </header>
      {findable && <FindBar words={words} finder={shown?.kind === 'markdown' ? inText : inPages} />}
      <div className="reader-body">
        {!shown ? (/^(xls|csv|tsv|ods|txt|log|html?|xhtml|epub|ipynb|json|xml|ya?ml)/.test(type) ? <WaitingText /> : <Waiting type={type} />) : shown.kind === 'pages' ? <Pages shown={shown} pane={pages} label={file} hits={inPages.hits} at={inPages.at - 1} /> : shown.kind === 'markdown' ? (
          <div className="article" ref={scroller} data-size={state.settings.textSize} tabIndex={0} role="region" aria-label={file}>
            <Markdown text={withoutPages(shown.text)} base={shown.base} onDrawn={onDrawn} find={words.search ?? ''} />
          </div>
        ) : (
          <div className="original-none"><Mascot size={84} mood={shown.message ? 'sad' : 'idle'} tone={toneOf(type)} />
            <p>{shown.message ?? `Marks cannot show ${type.toUpperCase()} files. Open it in its own app.`}</p>
            <Button variant="secondary" icon={<ExternalLink size={15} />} onClick={() => open('file')}>Open in its own app</Button></div>
        )}
      </div>
    </div>
  )
}

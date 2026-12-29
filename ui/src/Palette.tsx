import { useEffect, useMemo, useRef, useState } from 'react'
import { FileArchive, Folder, FolderOpen, Plus, ScanText, Search, Settings } from 'lucide-react'
import { useActions, folderName, viewOf, type View } from './actions'
import { get, plural, type MarkSummary } from './api'
import { Mascot, TypeIcon } from './Mascot'

type Item = { key: string; icon: React.ReactNode; label: string; note?: string; text?: string; run: () => void }

/** Search in every document, or jump to a folder or an action. */
export function Palette({ close }: { close: () => void }) {
  const { state, go, pick, ask, viewFolder } = useActions()
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<{ query: string; marks: MarkSummary[]; unread: number }>({ query: '', marks: [], unread: 0 })
  const [turn, setTurn] = useState(0)
  const [at, setAt] = useState(0)
  const dialog = useRef<HTMLDialogElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const q = query.trim()

  useEffect(() => { dialog.current?.showModal() }, [])
  useEffect(() => {
    if (!q) return setFound({ query: '', marks: [], unread: 0 })
    let live = true, again: ReturnType<typeof setTimeout>
    const timer = setTimeout(() => {
      get<{ marks: MarkSummary[]; unread: number }>('/api/search', { q }).then((d) => {
        if (!live) return
        setFound({ query: q, ...d })
        if (!turn) setAt(0)
        if (d.unread) again = setTimeout(() => setTurn((n) => n + 1), 1500)      // more is being read
      }).catch(() => {})
    }, turn ? 0 : 120)
    return () => { live = false; clearTimeout(timer); clearTimeout(again) }
  }, [q, turn])
  useEffect(() => setTurn(0), [q])

  const items = useMemo<Item[]>(() => {
    const open = (view: View) => () => { close(); go(view) }
    const mark = (m: MarkSummary): Item => ({
      key: m.id, icon: <TypeIcon type={m.id.toLowerCase().endsWith('.md') ? 'md' : m.type} />, label: m.name, text: m.snippet,
      note: m.hits ? plural(m.hits, 'match', 'matches') : m.folder,
      run: open(viewOf(m.id, m.hits ? q : undefined)),
    })
    if (!q) return [
      ...state.recent.slice(0, 6).flatMap((id) => state.marks.filter((m) => m.id === id)).map(mark),
      { key: '+add', icon: <Plus size={16} />, label: 'Add files', run: () => { close(); pick() } },
      { key: '+scan', icon: <ScanText size={16} />, label: 'Image to text', run: open({ name: 'scan' }) },
      { key: '+compress', icon: <FileArchive size={16} />, label: 'Compress', run: open({ name: 'compress' }) },
      { key: '+view', icon: <FolderOpen size={16} />, label: 'Open a folder', run: () => { close(); viewFolder() } },
      { key: '+set', icon: <Settings size={16} />, label: 'Open settings', run: () => { close(); ask({ kind: 'settings' }) } },
    ]
    return [
      ...found.marks.map(mark),
      ...state.folders.filter((f) => folderName(f).toLowerCase().includes(q.toLowerCase())).slice(0, 5)
        .map((f): Item => ({ key: `/${f}`, icon: <Folder size={16} />, label: folderName(f), note: 'Folder', run: open({ name: 'folder', folder: f }) })),
    ]
  }, [q, found, state, go, pick, ask, viewFolder, close])

  useEffect(() => { list.current?.children[at]?.scrollIntoView({ block: 'nearest' }) }, [at])
  const keys = (e: React.KeyboardEvent) => {
    const step = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0
    if (step && items.length) { e.preventDefault(); setAt((at + step + items.length) % items.length) }
    if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); items[at]?.run() }
  }
  return (
    <dialog ref={dialog} className="palette" aria-label="Search" onClose={close} onClick={(e) => e.target === dialog.current && close()}>
      <div className="palette-box">
        <label className="palette-field"><Search size={18} aria-hidden />
          <input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={keys} placeholder="Search in all documents"
            role="combobox" aria-expanded aria-controls="found" aria-activedescendant={items[at] ? `found-${at}` : undefined} spellCheck={false} />
        </label>
        <ul id="found" ref={list} role="listbox" aria-label="Results">
          {items.map((item, i) => (
            <li key={item.key} id={`found-${i}`} role="option" aria-selected={i === at} onPointerMove={() => at !== i && setAt(i)} onClick={item.run}>
              {item.icon}
              <div><span>{item.label}</span>{item.text && <small><Marked text={item.text} words={q} /></small>}</div>
              {item.note && <em>{item.note}</em>}
            </li>))}
        </ul>
        {q && !items.length && found.query === q && (
          <div className="palette-none"><Mascot size={72} mood={found.unread ? 'working' : 'sad'} /><p>{found.unread ? 'Nothing found yet.' : `No document contains "${q}".`}</p></div>)}
        {q && found.unread > 0 && <p className="palette-more" role="status">Still reading {plural(found.unread, 'document')}. More results may appear.</p>}
      </div>
    </dialog>
  )
}

function Marked({ text, words }: { text: string; words: string }) {
  const parts = words.split(/\s+/).filter(Boolean).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  if (!parts.length) return text
  return text.split(new RegExp(`(${parts.join('|')})`, 'gi')).map((t, i) => (i % 2 ? <mark key={i}>{t}</mark> : t))
}

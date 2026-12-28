import { useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import { ArrowDown, ArrowUp, GripVertical, Plus, X } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { Dialog } from '@/components/ui/dialog-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { SegmentedControl } from '@/components/ui/segmented-control-clean'
import { TextField } from '@/components/ui/text-field-clean'
import { combine, errorText, fileSize, plural, upload } from './api'
import { useActions } from './actions'
import { Mascot, TypeIcon } from './Mascot'

/** A file that waits to become a PDF: added by the user, or one that Marks can already see. */
export type Staged = { key: string; name: string; file?: File; root?: string; path?: string }
export type Draft = { items: Staged[]; folder: string; name?: string; skipped?: number }

const typeOf = (name: string) => name.split('.').pop()!.toLowerCase()
const stem = (name: string) => name.replace(/\.[^.]+$/, '')

function Picture({ item }: { item: Staged }) {
  const type = typeOf(item.name)
  const url = useMemo(() => (item.file && /^(png|jpe?g|webp|bmp)$/.test(type) ? URL.createObjectURL(item.file) : ''), [item.file, type])
  const [broken, setBroken] = useState(false)
  useEffect(() => () => { if (url) URL.revokeObjectURL(url) }, [url])
  return <span className="stage-picture">{url && !broken
    ? <img src={url} alt="" draggable={false} onError={() => setBroken(true)} /> : <TypeIcon type={type} size={30} />}</span>
}

/** Asks which files go into the PDF, and in which order, before anything is converted. */
export function Stage({ draft, change, close, started, dragging }: {
  draft: Draft; change: (draft: Draft) => void; close: () => void
  started: (ids: string[], draft: Draft) => void; dragging: boolean
}) {
  const { pick, convert } = useActions()
  const [problem, setProblem] = useState('')
  const { items } = draft
  const [together, setTogether] = useState(true)
  const [busy, setBusy] = useState(false)
  const [held, setHeld] = useState<string | null>(null)
  const list = useRef<HTMLUListElement>(null)
  const more = useRef<HTMLButtonElement>(null)
  const count = useRef(items.length)
  useEffect(() => {                                   // show what was just added
    if (items.length > count.current) list.current?.lastElementChild?.scrollIntoView({ block: 'nearest' })
    count.current = items.length
  }, [items.length])

  const one = together || items.length < 2
  const name = draft.name ?? (items[0] ? stem(items[0].name) : '')
  const pdfs = items.filter((i) => typeOf(i.name) === 'pdf').length
  const onlyPdf = items.length === 1 && pdfs === 1
  const place = (from: number, to: number) => {
    const next = [...items]
    next.splice(to, 0, ...next.splice(from, 1))
    change({ ...draft, name: draft.name, items: next })
  }
  const step = (from: number, by: 1 | -1) => {
    const key = items[from].key
    place(from, from + by)
    setTimeout(() => {                                // the row moved, and the focus goes with it
      const row = list.current?.querySelector(`[data-key="${key}"]`)
      const wanted = row?.querySelector<HTMLButtonElement>(`[data-step="${by}"]:not(:disabled)`) ?? row?.querySelector<HTMLButtonElement>('[data-step]:not(:disabled)')
      wanted?.focus()
    }, 0)
  }
  const over = (e: DragEvent, to: number) => {
    const from = items.findIndex((i) => i.key === held)
    if (from < 0) return
    e.preventDefault()
    const box = e.currentTarget.getBoundingClientRect()
    const passed = from < to ? e.clientY > box.top + box.height / 2 : e.clientY < box.top + box.height / 2
    if (from !== to && passed) place(from, to)
  }
  const make = async () => {
    setBusy(true)
    setProblem('')
    try {
      if (one) started([await combine(items, name, draft.folder)], draft)
      else {
        for (const i of items) {
          if (typeOf(i.name) === 'pdf') continue
          if (i.file) await upload(i.file, draft.folder, 'pdf')
          else convert(i.root!, i.path!, 'pdf')
        }
        started([], draft)
      }
    } catch (e) {
      setProblem(errorText(e))
      setBusy(false)
    }
  }
  return (
    <Dialog open size="md" title="Make a PDF" closeOnBackdrop={false} initialFocus={more} onOpenChange={(o) => !o && !busy && close()}
      description={one ? 'Pages follow the order of this list.' : 'Every file becomes a PDF of its own.'}
      footer={<>
        <Button variant="secondary" onClick={close} disabled={busy}>Cancel</Button>
        <Button onClick={make} loading={busy} disabled={!items.length || (one ? onlyPdf || !name.trim() : pdfs === items.length)}>
          {one ? 'Make PDF' : `Make ${plural(items.length - pdfs, 'PDF')}`}</Button></>}>
      <div className="stage" data-dragging={dragging || undefined}>
        {items.length > 1 && <SegmentedControl aria-label="Number of PDFs" value={one ? 'one' : 'each'} onChange={(v) => setTogether(v === 'one')}
          options={[{ value: 'one', label: 'One PDF' }, { value: 'each', label: 'Separate PDFs' }]} />}
        {items.length > 0 ? <ul ref={list} className="stage-list" aria-label="Files in this PDF">{items.map((i, n) => (
          <li key={i.key} data-key={i.key} data-held={held === i.key || undefined} draggable={one && items.length > 1 && !busy}
            onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', i.name); setHeld(i.key) }}
            onDragOver={(e) => over(e, n)} onDrop={(e) => held && e.preventDefault()} onDragEnd={() => setHeld(null)}>
            {one && items.length > 1 && <GripVertical size={15} className="stage-grip" aria-hidden />}
            <Picture item={i} />
            <div><span title={i.name}>{i.name}</span>
              <small>{!one && typeOf(i.name) === 'pdf' ? 'Already a PDF, so it is skipped' : i.file ? fileSize(i.file.size) : typeOf(i.name).toUpperCase()}</small></div>
            {one && items.length > 1 && <>
              <IconButton size="sm" data-step={-1} label={`Move ${i.name} up`} icon={<ArrowUp size={15} />} disabled={busy || n === 0} onClick={() => step(n, -1)} />
              <IconButton size="sm" data-step={1} label={`Move ${i.name} down`} icon={<ArrowDown size={15} />} disabled={busy || n === items.length - 1} onClick={() => step(n, 1)} />
            </>}
            <IconButton size="sm" label={`Remove ${i.name}`} icon={<X size={15} />} disabled={busy}
              onClick={() => { change({ ...draft, items: items.filter((x) => x !== i) }); more.current?.focus() }} />
          </li>))}</ul>
          : <div className="stage-none"><Mascot size={72} tone="red" mood="wide" /></div>}
        <button ref={more} type="button" className="stage-more" onClick={pick} disabled={busy}>
          <Plus size={16} aria-hidden /><span>{dragging ? 'Drop to add' : 'Add files or photos'}</span><small>Or drop them here, or paste a screenshot</small></button>
        {one && items.length > 0 && <TextField label="Name" value={name} maxLength={120} spellCheck={false} autoComplete="off" disabled={busy}
          onChange={(e) => change({ ...draft, name: e.target.value })} />}
        {!!draft.skipped && <p className="stage-note" role="status">{plural(draft.skipped, 'file')} skipped because Marks cannot turn that type into a PDF.</p>}
        {problem && <p className="stage-note stage-problem" role="alert">{problem}</p>}
        {onlyPdf && <p className="stage-note">This file is already a PDF. Add another file to put them together.</p>}
      </div>
    </Dialog>
  )
}

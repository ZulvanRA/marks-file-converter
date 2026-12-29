import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { ClipboardPaste, Copy, ExternalLink, ImagePlus, QrCode, X, ZoomIn, ZoomOut } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { Kbd } from '@/components/ui/kbd-clean'
import { SegmentedControl } from '@/components/ui/segmented-control-clean'
import { useActions } from './actions'
import { errorText, plural, post, scan, type Point, type Scanned } from './api'
import { Mascot, TypeIcon } from './Mascot'
import { useToast } from './Toasts'

export type Picture = { id: string; file?: File; root?: string; path?: string }
export const PICTURES = '.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff'
export const isPicture = (name: string) => PICTURES.split(',').some((t) => name.toLowerCase().endsWith(t))

/** One highlight: words `from` to `to`, counted over the whole picture, or one code. */
type Pick = { id: string; from: number; to: number; code?: number; edited?: string }
type Word = { line: number; start: number; end: number; shape: Point[]; box: [number, number, number, number] }

// Kept while Marks is open, so that a look at another page does not lose the highlights.
type Joined = { parts: { id: string; text: string }[]; text: string }
const memory: { id?: string; found?: Scanned; picks?: Pick[]; joined?: Joined | null } = {}

const boxOf = (shape: Point[]): Word['box'] => {
  const xs = shape.map((p) => p[0]), ys = shape.map((p) => p[1])
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
}
const points = (shape: Point[]) => shape.map((p) => p.join(',')).join(' ')
const isLink = (text: string) => /^(https?:\/\/|mailto:)\S+$/i.test(text.trim())
const fresh = () => crypto.randomUUID()

/** What is in the picture, once it has been read. */
export function useScanned(picture: Picture | null) {
  const [result, setResult] = useState<{ id?: string; found?: Scanned; problem?: string }>({ id: memory.id, found: memory.found })
  useEffect(() => {
    if (!picture || (memory.id === picture.id && memory.found)) return
    let live = true
    scan(picture).then((found) => {
      if (!live) return
      // Whoever opens a picture of a code wants what is in it.
      Object.assign(memory, { id: picture.id, found, joined: null, picks: found.codes.map((_, code) => ({ id: fresh(), from: -1, to: -1, code })) })
      setResult({ id: picture.id, found })
    }).catch((e) => live && setResult({ id: picture.id, problem: errorText(e) }))
    return () => { live = false }
  }, [picture])
  return picture && result.id === picture.id ? result : {}
}

export const ReadingWait = () => (
  <div className="nothing" role="status"><Mascot size={112} mood="working" tone="yellow" /><h2>Reading the picture</h2><p>Looking for text and QR codes. This takes a few seconds.</p></div>)

export function ScanHero({ problem, choose, dragging }: { problem?: string; choose: () => void; dragging: boolean }) {
  return (
    <section className="hero" data-dragging={dragging || undefined}>
      <Mascot size={148} follow tone="yellow" mood={problem ? 'sad' : dragging ? 'wide' : 'idle'} />
      <div className="hero-text">
        <h1>{dragging ? 'Drop it here' : problem ? 'That picture did not work' : 'Copy text out of a picture'}</h1>
        <p>{problem || 'Highlight the words you need and copy them. QR codes and barcodes are read too. Nothing is saved.'}</p>
        <div className="hero-actions"><Button size="lg" onClick={choose}>Choose a picture</Button></div>
        <p className="hero-hint"><ClipboardPaste size={14} aria-hidden /> Or paste a screenshot with <Kbd keys={['Ctrl', 'V']} platform="other" /></p>
      </div>
    </section>
  )
}

/** What was typed in the one field, with highlights that were added or removed since then. */
function follow({ parts, text }: Joined, now: Joined['parts']) {
  let out = text
  for (const old of parts) {
    const same = now.find((p) => p.id === old.id)
    if (same?.text === old.text || !old.text) continue
    const at = out.indexOf(old.text)
    if (at < 0) continue                           // it was changed by hand, so it stays
    const end = at + old.text.length
    out = same ? out.slice(0, at) + same.text + out.slice(end)
      : out[end] === '\n' ? out.slice(0, at) + out.slice(end + 1) : out.slice(0, at).replace(/\n$/, '') + out.slice(end)
  }
  const added = now.filter((p) => !parts.some((old) => old.id === p.id)).map((p) => p.text)
  return [...(out ? [out] : []), ...added].join('\n')
}

export function Reading({ found, choose, close }: { found: Scanned; choose: () => void; close: () => void }) {
  const { state, set } = useActions()
  const toast = useToast()
  const [picks, setPicks] = useState<Pick[]>(memory.picks ?? [])
  useEffect(() => { memory.picks = picks }, [picks])
  const [drag, setDrag] = useState<{ start: number; end: number; moved: boolean } | null>(null)
  const [active, setActive] = useState(0)                 // the line that the keyboard is on
  const [warm, setWarm] = useState<string | null>(null)   // the highlight of the field in use
  const [joinedEdit, setJoinedEdit] = useState<Joined | null>(memory.joined ?? null)      // typed in the one field
  useEffect(() => { memory.joined = joinedEdit }, [joinedEdit])
  useEffect(() => { if (!picks.length) setJoinedEdit(null) }, [picks])
  const separate = state.settings.scanFields !== 'joined'

  // ---- size
  const view = useRef<HTMLDivElement>(null)
  const svg = useRef<SVGSVGElement>(null)
  const [space, setSpace] = useState<[number, number]>([0, 0])
  const [zoom, setZoom] = useState(1)
  useLayoutEffect(() => {
    const el = view.current!
    const measure = () => setSpace([el.offsetWidth - 32, el.offsetHeight - 32])
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  // A long strip fits by its width, or its text would be too small to point at.
  const long = found.height > 2.2 * found.width
  const fit = Math.max(Math.min(space[0] / found.width, long ? 1 : space[1] / found.height, 1.5), 0.02)
  const scale = fit * zoom
  const px = 1 / scale                                    // one pixel of the screen, in the picture

  // ---- words
  const { words, spans } = useMemo(() => {
    const words: Word[] = [], spans: [number, number][] = []
    found.lines.forEach((l, line) => {
      spans.push([words.length, words.length + l.words.length - 1])
      for (const w of l.words) words.push({ ...w, line, box: boxOf(w.shape) })
    })
    return { words, spans }
  }, [found])
  /** The marked part of every line between two words. */
  const parts = (from: number, to: number) => {
    const out: { line: number; a: Word; b: Word }[] = []
    for (let i = from; i <= to; i++) {
      const last = out.at(-1)
      if (last?.line === words[i].line) last.b = words[i]
      else out.push({ line: words[i].line, a: words[i], b: words[i] })
    }
    return out
  }
  const shapes = (from: number, to: number) => parts(from, to).map(({ a, b }) => [a.shape[0], b.shape[1], b.shape[2], a.shape[3]])
  const textOf = (p: Pick) => p.edited ?? (p.code !== undefined ? found.codes[p.code].text
    : parts(p.from, p.to).map(({ line, a, b }) => found.lines[line].text.slice(a.start, b.end)).join('\n'))

  // ---- choosing
  const has = (p: Pick, i: number) => p.code === undefined && p.from <= i && i <= p.to
  const mark = (from: number, to: number) => setPicks((all) =>
    [...all.filter((p) => p.code !== undefined || p.to < from || p.from > to), { id: fresh(), from, to }])
  const toggleLine = (line: number) => {
    const [from, to] = spans[line]
    if (picks.some((p) => has(p, from) || (p.from >= from && p.to <= to && p.code === undefined)))
      setPicks(picks.filter((p) => p.code !== undefined || p.to < from || p.from > to))
    else mark(from, to)
  }
  const toggleWordAt = (i: number) => {
    const held = picks.find((p) => has(p, i))
    if (held) setPicks(picks.filter((p) => p !== held))
    else mark(...spans[words[i].line])
  }
  const toggleCode = (code: number) => setPicks((all) => (all.some((p) => p.code === code)
    ? all.filter((p) => p.code !== code) : [...all, { id: fresh(), from: -1, to: -1, code }]))

  /** The word under the pointer, or the closest one within `reach` pixels of the screen. */
  const wordAt = (e: { clientX: number; clientY: number }, reach: number) => {
    const box = svg.current!.getBoundingClientRect()
    const x = (e.clientX - box.left) * px, y = (e.clientY - box.top) * px
    let best = -1, far = reach * px
    words.forEach(({ box: [l, t, r, b] }, i) => {
      const d = Math.hypot(Math.max(l - x, 0, x - r), 2 * Math.max(t - y, 0, y - b))      // lines count more than columns
      if (d < far || (d === 0 && best < 0)) { far = d; best = i }
    })
    return best
  }
  const down = (e: PointerEvent) => {
    if (e.button !== 0 || (e.target as Element).closest('.scan-code')) return
    const start = wordAt(e, 24)
    if (start < 0) return
    e.currentTarget.setPointerCapture(e.pointerId)
    setDrag({ start, end: start, moved: false })
  }
  const from = useRef([0, 0])
  const move = (e: PointerEvent) => {
    if (!drag) return
    const end = wordAt(e, 1e6)
    const moved = drag.moved || end !== drag.start || Math.hypot(e.clientX - from.current[0], e.clientY - from.current[1]) > 6
    if (end !== drag.end || moved !== drag.moved) setDrag({ ...drag, end, moved })
  }
  const up = () => {
    if (!drag) return
    if (drag.moved) mark(Math.min(drag.start, drag.end), Math.max(drag.start, drag.end))
    else toggleWordAt(drag.start)
    setDrag(null)
  }
  const keys = (e: KeyboardEvent, active: number) => {
    const to = e.key === 'ArrowDown' ? active + 1 : e.key === 'ArrowUp' ? active - 1 : -1
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleLine(active) }
    else if (to >= 0 && to < spans.length) {
      e.preventDefault()
      setActive(to)
      svg.current!.querySelector<SVGElement>(`[data-line="${to}"]`)?.focus()
    }
  }

  // ---- getting it out
  const copy = async (text: string) => {
    try { await navigator.clipboard.writeText(text); toast('Text copied') } catch { toast('The text could not be copied. Try again.', 'danger') }
  }
  const visit = (url: string) => void post('/api/open', { what: 'link', url: url.trim() }).catch((e) => toast(errorText(e), 'danger'))
  const now = picks.map((p) => ({ id: p.id, text: textOf(p) }))
  const all = joinedEdit ? follow(joinedEdit, now) : now.map((p) => p.text).join('\n')
  const live = drag?.moved ? shapes(Math.min(drag.start, drag.end), Math.max(drag.start, drag.end)) : []
  const nothing = !found.lines.length && !found.codes.length

  return (
    <div className="reader scan">
      <header className="reader-head file-head">
        <TypeIcon type="scan" size={32} />
        <div className="reader-title"><h1 title={found.name}>{found.name}</h1>
          <p>{nothing ? 'No text found' : [found.lines.length && plural(found.lines.length, 'line'), found.codes.length && plural(found.codes.length, 'code')].filter(Boolean).join(' and ')}{found.more && '. Only the first page is shown'}</p></div>
        <div className="reader-tools">
          <IconButton label="Zoom out" icon={<ZoomOut size={16} />} disabled={zoom <= 1} onClick={() => setZoom(Math.max(1, zoom / 1.5))} />
          <IconButton label="Zoom in" icon={<ZoomIn size={16} />} disabled={zoom >= 5} onClick={() => setZoom(Math.min(5.1, zoom * 1.5))} />
          <Button variant="secondary" disabled={!words.length} onClick={() => mark(0, words.length - 1)}>Select all text</Button>
          <Button variant="secondary" icon={<ImagePlus size={15} />} onClick={choose}>Open another</Button>
          <IconButton label="Close picture" icon={<X size={16} />} onClick={close} />
        </div>
      </header>
      <div className="scan-view" ref={view}>
        <div className="scan-sheet" style={{ width: found.width * scale, height: found.height * scale }}>
          <img src={`/scan/${found.key}`} alt="" draggable={false} />
          <svg ref={svg} viewBox={`0 0 ${found.width} ${found.height}`} role="group" aria-label="Text in the picture" data-dragging={!!drag || undefined}
            onPointerDown={(e) => { from.current = [e.clientX, e.clientY]; down(e) }} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDrag(null)}
            onDoubleClick={(e) => { const i = wordAt(e, 24); if (i >= 0 && !(e.target as Element).closest('.scan-code')) mark(i, i) }}>
            <mask id="scan-holes" maskUnits="userSpaceOnUse" x="0" y="0" width={found.width} height={found.height}>
              <rect width="100%" height="100%" fill="#fff" />
              {[...found.lines, ...found.codes].map((l, i) => <polygon key={i} points={points(l.shape)} fill="#000" stroke="#000" strokeWidth={6 * px} strokeLinejoin="round" />)}
            </mask>
            {!nothing && <rect className="scan-dim" width="100%" height="100%" mask="url(#scan-holes)" />}
            {found.lines.map((l, i) => (
              <polygon key={i} className="scan-line" data-line={i} points={points(l.shape)} strokeWidth={2 * px} role="button" aria-label={l.text}
                aria-pressed={picks.some((p) => p.code === undefined && p.from <= spans[i][1] && p.to >= spans[i][0])}
                tabIndex={i === active ? 0 : -1} onFocus={() => setActive(i)} onKeyDown={(e) => keys(e, i)} />))}
            {found.codes.map((c, i) => (
              <polygon key={i} className="scan-code" points={points(c.shape)} strokeWidth={3 * px} role="button" aria-label={`${c.kind}: ${c.text}`} tabIndex={0}
                aria-pressed={picks.some((p) => p.code === i)} onClick={() => toggleCode(i)}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleCode(i) } }} />))}
            <g className="scan-marks">
              {picks.map((p, n) => {
                const list = p.code !== undefined ? [found.codes[p.code].shape] : shapes(p.from, p.to)
                const [x, y] = boxOf(list[0])
                const cx = Math.max(x - 9 * px, 10 * px), cy = Math.max(y - 4 * px, 10 * px)
                return (
                  <g key={p.id} data-warm={warm === p.id || undefined}>
                    {list.map((s, i) => <polygon key={i} points={points(s)} strokeWidth={2 * px} />)}
                    {separate && picks.length > 1 && <><circle cx={cx} cy={cy} r={9 * px} /><text x={cx} y={cy} fontSize={11 * px}>{n + 1}</text></>}
                  </g>)
              })}
              {live.map((s, i) => <polygon key={i} points={points(s)} strokeWidth={2 * px} />)}
            </g>
          </svg>
        </div>
      </div>
      <section className="scan-fields" aria-label="Highlighted text">
        <header>
          <h2>Highlighted text</h2>
          <SegmentedControl size="sm" aria-label="How to show the highlights" value={separate ? 'separate' : 'joined'}
            onChange={(v) => set({ scanFields: v as 'separate' | 'joined' })}
            options={[{ value: 'separate', label: 'Separate fields' }, { value: 'joined', label: 'One field' }]} />
          <Button size="sm" variant="ghost" disabled={!picks.length} onClick={() => setPicks([])}>Clear</Button>
          <Button size="sm" icon={<Copy size={14} />} disabled={!picks.length} onClick={() => copy(all)}>{separate && picks.length > 1 ? 'Copy all' : 'Copy'}</Button>
        </header>
        {!picks.length ? <p className="scan-hint">{nothing ? 'Marks found no text or codes in this picture. Try a sharper or larger one.'
          : 'Drag over the words you want, or click a line. Highlight more to add more.'}</p>
          : separate ? <ul>{picks.map((p, n) => {
            const text = textOf(p)
            return (
              <li key={p.id} onFocus={() => setWarm(p.id)} onBlur={() => setWarm(null)} onPointerEnter={() => setWarm(p.id)} onPointerLeave={() => setWarm(null)}>
                <span className="scan-number" aria-hidden>{p.code !== undefined ? <QrCode size={14} /> : n + 1}</span>
                <textarea rows={1} value={text} spellCheck={false} aria-label={p.code !== undefined ? found.codes[p.code].kind : `Highlight ${n + 1}`}
                  onChange={(e) => setPicks(picks.map((x) => (x === p ? { ...p, edited: e.target.value } : x)))} />
                {isLink(text) && <IconButton size="sm" label="Open link in browser" icon={<ExternalLink size={15} />} onClick={() => visit(text)} />}
                {picks.length > 1 && <IconButton size="sm" label={`Copy highlight ${n + 1}`} icon={<Copy size={15} />} onClick={() => copy(text)} />}
                <IconButton size="sm" label={`Remove highlight ${n + 1}`} icon={<X size={15} />} onClick={() => setPicks(picks.filter((x) => x !== p))} />
              </li>)
          })}</ul>
          : <ul><li><textarea rows={2} value={all} spellCheck={false} aria-label="Highlighted text" onChange={(e) => setJoinedEdit({ parts: now, text: e.target.value })} />
            {isLink(all) && <IconButton size="sm" label="Open link in browser" icon={<ExternalLink size={15} />} onClick={() => visit(all)} />}</li></ul>}
      </section>
    </div>
  )
}

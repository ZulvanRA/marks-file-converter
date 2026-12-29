import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button-clean'
import { ActionsContext, folderName, useActions, viewOf, type Actions, type Ask, type View } from './actions'
import { droppedFiles, errorText, get, isActive, isHidden, linkPictures, plural, post, TARGET_NAMES, upload, type AppState, type Conversion, type MarkSummary, type Target } from './api'
import { canCompress, COMPRESSIBLE } from './Compress'
import { Dialogs } from './Dialogs'
import { Home, iconType } from './Home'
import { ListPage } from './MarkList'
import { Mascot, toneOf } from './Mascot'
import { OutsidePage } from './Outside'
import { Palette } from './Palette'
import { Reader } from './Reader'
import { isPicture, PICTURES, type Picture } from './Scan'
import { Sidebar } from './Sidebar'
import { Stage, type Draft, type Staged } from './Stage'
import { Titlebar } from './Titlebar'
import { Toasts, useToast } from './Toasts'
import { Tray } from './Tray'
import { FileView } from './Viewer'
import { WaitingApp } from './Waiting'

/** What the window knows before the first answer of the server. */
const start = new URLSearchParams(location.search)
if (start.has('dark') ? start.get('dark') === '1' : matchMedia('(prefers-color-scheme: dark)').matches) document.documentElement.classList.add('dark')

/** The Library is on a drive that is not connected, or its folder was moved. */
function Missing() {
  const { state, refresh, go } = useActions()
  const toast = useToast()
  const choose = async () => {
    try {
      const { changed } = await post<{ changed: boolean }>('/api/library/choose')
      if (changed) { go({ name: 'home' }); await refresh() }
    } catch (e) { toast(errorText(e), 'danger') }
  }
  return (
    <div className="nothing"><Mascot size={112} mood="sad" /><h2>Your Library folder cannot be found</h2>
      <p>Connect the drive it is on, then try again. If you moved the folder, choose where it is now.</p><code>{state.settings.library}</code>
      <div className="nothing-tools"><Button onClick={() => void refresh()}>Try again</Button><Button variant="secondary" onClick={choose}>Choose a folder</Button></div></div>
  )
}

export default function App() {
  return <Toasts><Marks /></Toasts>
}

function Marks() {
  const toast = useToast()
  const [state, setState] = useState<AppState | null>(null)
  const [problem, setProblem] = useState('')
  const [view, setView] = useState<View>({ name: 'home' })
  const [ask, setAsk] = useState<Ask | null>(null)
  const [palette, setPalette] = useState(false)
  const [dragging, setDragging] = useState(false)
  const files = useRef<HTMLInputElement>(null)
  const folder = useRef<HTMLInputElement>(null)
  const pictures = useRef<HTMLInputElement>(null)
  const [picture, setPicture] = useState<Picture | null>(null)      // in Image to text
  const heavy = useRef<HTMLInputElement>(null)
  const [bulky, setBulky] = useState<Picture | null>(null)          // in Compress
  const guard = useRef<Actions['guard']['current']>(null)
  const alone = useRef<string | null>(null)            // a single file that opens when it is ready
  const [draft, setDraft] = useState<Draft | null>(null)      // files that wait to become one PDF
  const drafts = useRef(new Map<string, Draft>())      // of PDFs in the making, to change them if one fails
  const addRef = useRef<(list: File[]) => Promise<void>>(async () => {})
  const now = useRef({ view, state, draft })
  now.current = { view, state, draft }

  const refresh = useCallback(async () => {
    try {
      setState(await get<AppState>('/api/state'))
      setProblem('')
    } catch (e) { setProblem(errorText(e)) }
  }, [])
  useEffect(() => {
    void refresh()
    addEventListener('focus', refresh)                  // files may have changed in File Explorer
    return () => removeEventListener('focus', refresh)
  }, [refresh])

  const go = useCallback((next: View) => {
    const move = () => { alone.current = null; setView(next) }
    if (!guard.current?.(move)) move()
  }, [])

  const set = useCallback((values: Partial<AppState['settings']>) => {
    setState((s) => (s ? { ...s, settings: { ...s.settings, ...values } } : s))
    post('/api/settings', values).catch((e) => toast(errorText(e), 'danger'))
  }, [toast])

  // ---- conversions
  const poll = useCallback(async () => {
    const before = now.current.state?.conversions ?? []
    const list = await get<Conversion[]>('/api/conversions').catch(() => null)
    if (!list) return
    const ended = list.some((c) => !isActive(c) && before.some((b) => b.id === c.id && isActive(b)))
    setState((s) => (s ? { ...s, conversions: list } : s))
    if (ended) await refresh()
    const single = list.find((c) => c.id === alone.current)
    if (single && !isActive(single)) {
      alone.current = null
      if (single.status === 'done' && single.mark && now.current.view.name === 'home') setView(viewOf(single.mark))
    }
  }, [refresh])
  const working = !!state?.conversions.some(isActive)
  useEffect(() => {
    if (!working) return
    const timer = setInterval(poll, 500)
    return () => clearInterval(timer)
  }, [working, poll])

  const stage = useCallback((items: Staged[], folder: string, skipped = 0) =>
    setDraft((d) => (d ? { ...d, skipped, items: [...d.items, ...items] } : { items, folder, skipped })), [])
  const readFile = useCallback((list: File[]) => {
    const file = list.find((f) => isPicture(f.name))
    if (!file) return toast('Image to text reads PNG, JPG, WebP, BMP and TIFF pictures.', 'danger')
    if (list.length > 1) toast('Only the first picture was opened')
    setPicture({ id: crypto.randomUUID(), file })
  }, [toast])
  const shrinkFile = useCallback((list: File[]) => {
    const file = list.find((f) => canCompress(f.name))
    if (!file) return toast('Compress works with PDF, JPG, PNG, WebP and BMP files.', 'danger')
    if (list.length > 1) toast('Only the first file was opened')
    setBulky({ id: crypto.randomUUID(), file })
  }, [toast])
  /** Files that are dropped or pasted go to what is on the screen. */
  const receive = useCallback((list: File[]) => {
    const { view, draft } = now.current
    if (draft || (view.name !== 'scan' && view.name !== 'compress')) return void addRef.current(list)
    if (list.length) (view.name === 'scan' ? readFile : shrinkFile)(list)
  }, [readFile, shrinkFile])
  const add = useCallback(async (list: File[]) => {
    const { state, view, draft } = now.current
    if (!state || !list.length) return
    const into = draft ? 'pdf' : state.settings.target
    const types = into === 'pdf' ? [...state.targets.pdf, '.pdf'] : state.targets[into]
    const wanted = list.filter((f) => !isHidden(f))
    await linkPictures(wanted)
    const known = wanted.length > 1 || into === 'pdf' ? wanted.filter((f) => types.some((t) => f.name.toLowerCase().endsWith(t))) : wanted
    const skipped = wanted.length - known.length
    if (skipped && !(into === 'pdf' && (draft || known.length))) toast(`${plural(wanted.length - known.length, 'file')} skipped because Marks cannot turn that type into ${TARGET_NAMES[into]}`, 'danger')
    const target = view.name === 'folder' ? view.folder : view.name === 'mark' ? state.marks.find((m) => m.id === view.id)?.folder ?? '' : view.name === 'file' && !view.root ? view.path.split('/').slice(0, -1).join('/') : ''
    if (into === 'pdf') {
      if (known.length || draft) stage(known.map((file) => ({ key: crypto.randomUUID(), name: file.name, file })), target, skipped)
      return
    }
    for (const file of known) {
      try {
        const id = await upload(file, target, into)
        alone.current = known.length === 1 ? id : null
      } catch (e) { toast(`${file.name}: ${errorText(e)}`, 'danger') }
      await poll()
    }
  }, [poll, toast, stage])

  addRef.current = add

  useEffect(() => {
    let depth = 0
    const has = (e: DragEvent) => !!e.dataTransfer?.types.includes('Files')
    const enter = (e: DragEvent) => { if (has(e)) { e.preventDefault(); depth++; setDragging(true) } }
    const leave = (e: DragEvent) => { if (has(e) && --depth <= 0) { depth = 0; setDragging(false) } }
    const over = (e: DragEvent) => { if (has(e)) { e.preventDefault(); e.dataTransfer!.dropEffect = 'copy' } }
    const drop = (e: DragEvent) => {
      if (!has(e)) return
      e.preventDefault()
      depth = 0
      setDragging(false)
      droppedFiles(e.dataTransfer!).then(receive).catch(() => toast('Those files could not be read. Try adding them with Add files.', 'danger'))
    }
    const paste = (e: ClipboardEvent) => {
      const list = [...(e.clipboardData?.files ?? [])]
      if (!list.length || (e.target as HTMLElement).closest?.('textarea')) return
      if ((e.target as HTMLElement).closest?.('input') && e.clipboardData?.getData('text')) return
      e.preventDefault()
      const stamp = new Date().toLocaleString('sv').replace(/:/g, '.')
      receive(list.map((f) => (f.name === 'image.png' ? new File([f], `Screenshot ${stamp}.png`, { type: f.type }) : f)))
    }
    const keys = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.key.toLowerCase() === 'k') { e.preventDefault(); if (!document.querySelector('dialog[open]')) setPalette(true) }
      if (e.ctrlKey && e.key.toLowerCase() === 'b') { e.preventDefault(); const s = now.current.state; if (s) set({ sidebar: !s.settings.sidebar }) }
      if (e.ctrlKey && e.key.toLowerCase() === 'o') { e.preventDefault(); if (now.current.draft || !document.querySelector('dialog[open]')) files.current?.click() }
    }
    const list: [string, EventListener][] = [['dragenter', enter as EventListener], ['dragleave', leave as EventListener],
      ['dragover', over as EventListener], ['drop', drop as EventListener], ['paste', paste as EventListener], ['keydown', keys as EventListener]]
    list.forEach(([n, f]) => addEventListener(n, f))
    return () => list.forEach(([n, f]) => removeEventListener(n, f))
  }, [receive, toast, set])

  // ---- theme
  const theme = state?.settings.theme
  useEffect(() => {
    const media = matchMedia('(prefers-color-scheme: dark)')
    if (!theme) return
    const apply = () => {
      const dark = theme === 'dark' || (theme === 'system' && media.matches)
      document.documentElement.classList.toggle('dark', dark)
      post('/api/window', { do: 'color', dark }).catch(() => {})
    }
    apply()
    media.addEventListener('change', apply)
    return () => media.removeEventListener('change', apply)
  }, [theme])

  const viewFolder = useCallback(async () => {
    try {
      const { root } = await post<{ root: string | null }>('/api/view/open')
      if (!root) return
      await refresh()
      go({ name: 'outside', root, path: '' })
    } catch (e) { toast(errorText(e), 'danger') }
  }, [refresh, go, toast])
  const convert = useCallback(async (root: string, path: string, target: Target) => {
    if (target === 'pdf' && !now.current.draft) {
      const parts = path.split('/')
      const name = parts.pop()!
      return stage([{ key: crypto.randomUUID(), name, root, path }], root ? '' : parts.join('/'))
    }
    try { await post('/api/convert', { root, path, target }) } catch (e) { toast(errorText(e), 'danger') }
    await poll()
  }, [poll, toast, stage])
  const favorite = useCallback(async (m: MarkSummary) => {
    try { await post('/api/mark/favorite', { id: m.id, value: !m.favorite }); await refresh() } catch (e) { toast(errorText(e), 'danger') }
  }, [refresh, toast])
  const closePalette = useCallback(() => setPalette(false), [])
  const actions = useMemo<Actions | null>(() => state && {
    state, view, go, ask: setAsk, refresh, add, favorite, guard, set, viewFolder: () => void viewFolder(), convert: (r, p, t) => void convert(r, p, t),
    readPicture: (root, path) => { setPicture({ id: crypto.randomUUID(), root, path }); go({ name: 'scan' }) },
    compress: (root, path) => { setBulky({ id: crypto.randomUUID(), root, path }); go({ name: 'compress' }) },
    pick: () => files.current?.click(), search: () => setPalette(true),
  }, [state, view, go, refresh, add, favorite, set, viewFolder, convert])

  const bar = state ? state.settings.window === 'borderless' : start.get('borderless') === '1'
  if (!actions || !state) return <>{bar && <Titlebar />}{problem
    ? <div className="nothing"><Mascot size={112} mood="sad" /><h2>Marks could not start</h2><p>{problem}</p></div> : <WaitingApp wide={start.get('sidebar') !== '0'} />}</>
  const target = state.settings.target
  const place = view.name === 'folder' && view.folder ? ` in ${folderName(view.folder)}` : ''
  const chosen = (e: React.ChangeEvent<HTMLInputElement>) => { void add([...(e.target.files ?? [])]); e.target.value = '' }
  return (
    <ActionsContext.Provider value={actions}>
      {bar && <Titlebar />}
      <div className="app" data-wide={state.settings.sidebar || undefined}>
        <Sidebar />
        <main>
          {state.settings.missing ? <Missing /> : view.name === 'home' || view.name === 'scan' || view.name === 'compress' ? <Home dragging={dragging} pickFolder={() => folder.current?.click()}
              picture={picture} setPicture={setPicture} choosePicture={() => pictures.current?.click()}
              bulky={bulky} setBulky={setBulky} chooseBulky={() => heavy.current?.click()} />
            : view.name === 'mark' ? <Reader key={view.id} id={view.id} find={view.find} />
            : view.name === 'file' ? <FileView key={view.root + view.path} root={view.root} path={view.path} find={view.find} />
            : view.name === 'outside' ? <OutsidePage root={view.root} path={view.path} /> : <ListPage />}
        </main>
      </div>
      {dragging && !draft && view.name !== 'home' && !(view.name === 'scan' && !picture) && !(view.name === 'compress' && !bulky) && <div className="drop"><Mascot size={140} mood="wide" tone={view.name === 'scan' || view.name === 'compress' ? toneOf(view.name) : toneOf(iconType(target))} /><strong>{view.name === 'scan' ? 'Drop to read the text' : view.name === 'compress' ? 'Drop to make it smaller' : `Drop to turn into ${TARGET_NAMES[target]}${place}`}</strong></div>}
      {draft && <Stage draft={draft} change={setDraft} close={() => setDraft(null)} dragging={dragging}
        started={(ids, made) => { ids.forEach((id) => drafts.current.set(id, made)); alone.current = ids[0] ?? null; setDraft(null); void poll() }} />}
      <Tray poll={() => void poll()} edit={(id) => (drafts.current.has(id) ? () => setDraft(drafts.current.get(id)!) : undefined)} />
      {palette && <Palette close={closePalette} />}
      <Dialogs ask={ask} close={() => setAsk(null)} />
      <input ref={files} type="file" multiple hidden accept={(draft || target === 'pdf' ? [...state.targets.pdf, '.pdf'] : state.targets[target]).join(',')} onChange={chosen} />
      <input ref={pictures} type="file" hidden accept={PICTURES} onChange={(e) => { const list = [...(e.target.files ?? [])]; e.target.value = ''; if (list.length) readFile(list) }} />
      <input ref={heavy} type="file" hidden accept={COMPRESSIBLE} onChange={(e) => { const list = [...(e.target.files ?? [])]; e.target.value = ''; if (list.length) shrinkFile(list) }} />
      <input ref={(el) => { folder.current = el; el?.setAttribute('webkitdirectory', '') }} type="file" hidden onChange={chosen} />
    </ActionsContext.Provider>
  )
}

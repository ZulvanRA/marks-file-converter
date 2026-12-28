import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ActionsContext, folderName, type Actions, type Ask, type View } from './actions'
import { droppedFiles, errorText, get, isActive, plural, post, upload, type AppState, type Conversion, type MarkSummary } from './api'
import { Dialogs } from './Dialogs'
import { Home } from './Home'
import { ListPage } from './MarkList'
import { Mascot } from './Mascot'
import { Palette } from './Palette'
import { Reader } from './Reader'
import { Sidebar } from './Sidebar'
import { Toasts, useToast } from './Toasts'
import { Tray } from './Tray'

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
  const guard = useRef<Actions['guard']['current']>(null)
  const alone = useRef<string | null>(null)            // a single file that opens when it is ready
  const now = useRef({ view, state })
  now.current = { view, state }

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
      if (single.status === 'done' && single.mark && now.current.view.name === 'home') setView({ name: 'mark', id: single.mark })
    }
  }, [refresh])
  const working = !!state?.conversions.some(isActive)
  useEffect(() => {
    if (!working) return
    const timer = setInterval(poll, 500)
    return () => clearInterval(timer)
  }, [working, poll])

  const add = useCallback(async (list: File[]) => {
    const { state, view } = now.current
    if (!state || !list.length) return
    const hidden = (f: File) => f.name.startsWith('~$') || f.name.startsWith('.') || /^(thumbs\.db|desktop\.ini)$/i.test(f.name)
    const wanted = list.filter((f) => !hidden(f))
    const known = wanted.length > 1 ? wanted.filter((f) => state.types.some((t) => f.name.toLowerCase().endsWith(t))) : wanted
    if (known.length < wanted.length) toast(`${plural(wanted.length - known.length, 'file')} skipped because Marks cannot read that type`, 'danger')
    const target = view.name === 'folder' ? view.folder : view.name === 'mark' ? state.marks.find((m) => m.id === view.id)?.folder ?? '' : ''
    for (const file of known) {
      try {
        const id = await upload(file, target)
        alone.current = known.length === 1 ? id : null
      } catch (e) { toast(`${file.name}: ${errorText(e)}`, 'danger') }
      await poll()
    }
  }, [poll, toast])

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
      droppedFiles(e.dataTransfer!).then(add).catch(() => toast('Those files could not be read. Try adding them with Add files.', 'danger'))
    }
    const paste = (e: ClipboardEvent) => {
      const list = [...(e.clipboardData?.files ?? [])]
      if (!list.length || (e.target as HTMLElement).closest?.('textarea,input')) return
      e.preventDefault()
      const stamp = new Date().toLocaleString('sv').replace(/:/g, '.')
      void add(list.map((f) => (f.name === 'image.png' ? new File([f], `Screenshot ${stamp}.png`, { type: f.type }) : f)))
    }
    const keys = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.key.toLowerCase() === 'k') { e.preventDefault(); if (!document.querySelector('dialog[open]')) setPalette(true) }
      if (e.ctrlKey && e.key.toLowerCase() === 'o') { e.preventDefault(); files.current?.click() }
    }
    const list: [string, EventListener][] = [['dragenter', enter as EventListener], ['dragleave', leave as EventListener],
      ['dragover', over as EventListener], ['drop', drop as EventListener], ['paste', paste as EventListener], ['keydown', keys as EventListener]]
    list.forEach(([n, f]) => addEventListener(n, f))
    return () => list.forEach(([n, f]) => removeEventListener(n, f))
  }, [add, toast])

  // ---- theme
  const theme = state?.settings.theme ?? 'system'
  useEffect(() => {
    const media = matchMedia('(prefers-color-scheme: dark)')
    const apply = () => document.documentElement.classList.toggle('dark', theme === 'dark' || (theme === 'system' && media.matches))
    apply()
    media.addEventListener('change', apply)
    return () => media.removeEventListener('change', apply)
  }, [theme])

  const favorite = useCallback(async (m: MarkSummary) => {
    try { await post('/api/mark/favorite', { id: m.id, value: !m.favorite }); await refresh() } catch (e) { toast(errorText(e), 'danger') }
  }, [refresh, toast])
  const closePalette = useCallback(() => setPalette(false), [])
  const actions = useMemo<Actions | null>(() => state && {
    state, view, go, ask: setAsk, refresh, add, favorite, guard,
    pick: () => files.current?.click(), search: () => setPalette(true),
  }, [state, view, go, refresh, add, favorite])

  if (!actions || !state) return problem
    ? <div className="nothing"><Mascot size={112} mood="sad" /><h2>Marks could not start</h2><p>{problem}</p></div> : null
  const target = view.name === 'folder' ? folderName(view.folder) : 'your Library'
  const chosen = (e: React.ChangeEvent<HTMLInputElement>) => { void add([...(e.target.files ?? [])]); e.target.value = '' }
  return (
    <ActionsContext.Provider value={actions}>
      <div className="app">
        <Sidebar />
        <main>
          {view.name === 'home' ? <Home dragging={dragging} pickFolder={() => folder.current?.click()} />
            : view.name === 'mark' ? <Reader key={view.id} id={view.id} find={view.find} /> : <ListPage />}
        </main>
      </div>
      {dragging && view.name !== 'home' && <div className="drop"><Mascot size={140} mood="wide" /><strong>Drop to add to {target}</strong></div>}
      <Tray poll={() => void poll()} />
      {palette && <Palette close={closePalette} />}
      <Dialogs ask={ask} close={() => setAsk(null)} />
      <input ref={files} type="file" multiple hidden accept={state.types.join(',')} onChange={chosen} />
      <input ref={(el) => { folder.current = el; el?.setAttribute('webkitdirectory', '') }} type="file" hidden onChange={chosen} />
    </ActionsContext.Provider>
  )
}

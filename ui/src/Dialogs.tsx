import { useEffect, useState, type FormEvent } from 'react'
import { ChevronLeft, ChevronRight, CloudAlert, FolderOpen } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { AlertDialog, Dialog } from '@/components/ui/dialog-clean'
import { SegmentedControl } from '@/components/ui/segmented-control-clean'
import { Select } from '@/components/ui/select-clean'
import { TextField } from '@/components/ui/text-field-clean'
import { folderName, useActions, viewOf, type Ask, type View } from './actions'
import { errorText, get, isMark, plural, post, type TextSize, type Theme } from './api'
import { Mascot } from './Mascot'
import { useToast } from './Toasts'

export function Dialogs({ ask, close }: { ask: Ask | null; close: () => void }) {
  if (!ask) return null
  if (ask.kind === 'settings') return <Settings close={close} />
  if (ask.kind === 'licenses') return <Licenses close={close} />
  if (ask.kind === 'versions') return <Versions ask={ask} close={close} />
  if (ask.kind === 'move' || ask.kind === 'move-folder') return <Move ask={ask} close={close} />
  if (ask.kind === 'rename' || ask.kind === 'rename-folder') return <Name ask={ask} close={close} />
  return <Confirm ask={ask} close={close} />
}

const shows = (view: View, id: string) => (view.name === 'mark' && view.id === id) || (view.name === 'file' && !view.root && view.path === id)

type Of<K extends Ask['kind']> = Extract<Ask, { kind: K }>

function Name({ ask, close }: { ask: Of<'rename' | 'rename-folder'>; close: () => void }) {
  const { view, go, refresh } = useActions()
  const [name, setName] = useState(ask.kind === 'rename' ? ask.mark.name : folderName(ask.folder))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const words = { rename: ['Rename document', 'Rename'], 'rename-folder': ['Rename folder', 'Rename'] }[ask.kind]
  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return setError('Enter a name.')
    setBusy(true)
    try {
      if (ask.kind === 'rename') {
        const { id } = await post<{ id: string }>('/api/mark/move', { id: ask.mark.id, name })
        await refresh()
        if (shows(view, ask.mark.id)) go(viewOf(id))
      } else {
        const { id } = await post<{ id: string }>('/api/folder/rename', { id: ask.folder, name })
        await refresh()
        go({ name: 'folder', folder: id })
      }
      close()
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }
  return (
    <Dialog open size="sm" title={words[0]} onOpenChange={(o) => !o && close()} footer={<>
      <Button variant="secondary" onClick={close}>Cancel</Button>
      <Button type="submit" form="name-form" loading={busy}>{words[1]}</Button></>}>
      <form id="name-form" onSubmit={save}>
        <TextField label="Name" value={name} error={error || undefined} maxLength={120} spellCheck={false} autoComplete="off"
          onFocus={(e) => e.target.select()} onChange={(e) => { setName(e.target.value); setError('') }} />
      </form>
    </Dialog>
  )
}

const NEW = '*'          // not allowed in a folder name, so it cannot be a real folder

const TOP = '/'          // stands for the Library itself: a Select needs a value that is not empty

function Move({ ask, close }: { ask: Of<'move' | 'move-folder'>; close: () => void }) {
  const { state, view, go, refresh } = useActions()
  const moving = ask.kind === 'move-folder' ? ask.folder : null
  const now = ask.kind === 'move' ? ask.mark.folder : ask.folder.split('/').slice(0, -1).join('/')
  const [folder, setFolder] = useState(now)
  const [name, setName] = useState('')
  const [inside, setInside] = useState(now)          // where a new folder goes
  const folders = [{ value: TOP, label: 'Library' }, ...state.folders.filter((f) => f !== moving && !f.startsWith(`${moving}/`)).map((f) => ({ value: f, label: f.split('/').join(' / ') }))]
  const fresh = folder === NEW
  const toast = useToast()
  const save = async () => {
    try {
      const to = fresh ? (await post<{ id: string }>('/api/folder/create', { parent: inside, name })).id : folder
      const { id } = ask.kind === 'move' ? await post<{ id: string }>('/api/mark/move', { id: ask.mark.id, folder: to })
        : await post<{ id: string }>('/api/folder/move', { id: ask.folder, parent: to })
      await refresh()
      if (ask.kind === 'move-folder') go({ name: 'folder', folder: id })
      else if (shows(view, ask.mark.id)) go(viewOf(id))
      toast(`Moved to ${folderName(to)}`)
      close()
    } catch (e) { toast(errorText(e), 'danger') }
  }
  return (
    <Dialog open size="sm" title={moving ? 'Move folder' : 'Move document'} description={ask.kind === 'move' ? ask.mark.name : folderName(ask.folder)} onOpenChange={(o) => !o && close()} footer={<>
      <Button variant="secondary" onClick={close}>Cancel</Button>
      <Button onClick={save} disabled={folder === now || (fresh && !name.trim())}>Move</Button></>}>
      <Select label={moving ? 'Move into' : 'Folder'} value={folder || TOP} onChange={(v) => setFolder(v === TOP ? '' : v)} options={[...folders, { value: NEW, label: 'New folder' }]} />
      {fresh && <div className="move-name"><TextField label="Folder name" value={name} maxLength={120} autoFocus onChange={(e) => setName(e.target.value)} />
        {folders.length > 1 && <Select label="Inside" value={inside || TOP} onChange={(v) => setInside(v === TOP ? '' : v)} options={folders} />}</div>}
    </Dialog>
  )
}

function Confirm({ ask, close }: { ask: Of<'delete' | 'delete-folder' | 'again'>; close: () => void }) {
  const { state, view, go, refresh } = useActions()
  const toast = useToast()
  const inside = ask.kind === 'delete-folder' ? state.marks.filter((m) => m.folder === ask.folder || m.folder.startsWith(`${ask.folder}/`)).length : 0
  const text = ask.kind === 'delete' ? {
    title: `Delete "${ask.mark.name}"?`, confirm: 'Move to Recycle Bin',
    body: isMark(ask.mark.id)
      ? 'The document and its copy of the original go to the Recycle Bin. The file you added it from is not touched.'
      : 'The document goes to the Recycle Bin. The file it was made from is not touched.',
  } : ask.kind === 'delete-folder' ? {
    title: `Delete "${folderName(ask.folder)}"?`, confirm: 'Move to Recycle Bin',
    body: inside ? `The folder and ${plural(inside, 'document')} in it go to the Recycle Bin.` : 'The folder goes to the Recycle Bin.',
  } : {
    title: 'Convert again?', confirm: 'Convert again',
    body: ask.mark.corrected ? 'Your corrections will be replaced by a new conversion. You can bring the current text back with Earlier versions.'
      : 'The text is replaced by a new conversion. You can bring the current text back with Earlier versions.',
  }
  const run = async () => {
    try {
      if (ask.kind === 'again') await post('/api/conversion/again', { mark: ask.mark.id })
      else if (ask.kind === 'delete') {
        await post('/api/mark/delete', { id: ask.mark.id })
        if (shows(view, ask.mark.id)) go({ name: 'folder', folder: ask.mark.folder })
      } else {
        await post('/api/folder/delete', { id: ask.folder })
        go({ name: 'folder', folder: ask.folder.split('/').slice(0, -1).join('/') })
      }
      await refresh()
    } catch (e) { toast(errorText(e), 'danger') }
    close()
  }
  return <AlertDialog open danger={ask.kind !== 'again'} title={text.title} description={text.body} confirmLabel={text.confirm}
    onConfirm={run} onOpenChange={(o) => !o && close()} />
}

/** Texts that a new conversion replaced. */
function Versions({ ask: { mark }, close }: { ask: Of<'versions'>; close: () => void }) {
  const { refresh } = useActions()
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const restore = async (name: string) => {
    setBusy(name)
    try {
      await post('/api/mark/restore', { id: mark.id, name })
      await refresh()
      toast('Earlier version restored')
      close()
    } catch (e) { toast(errorText(e), 'danger'); setBusy('') }
  }
  return (
    <Dialog open size="sm" title="Earlier versions" description="Restoring one keeps the current text here as well." onOpenChange={(o) => !o && close()} footer={<Button onClick={close}>Done</Button>}>
      <ul className="versions">{mark.backups.map((b) => (
        <li key={b.name}><span>{new Date(b.time * 1000).toLocaleDateString('en', { day: 'numeric', month: 'short', year: 'numeric' })}, {new Date(b.time * 1000).toLocaleTimeString('en', { hour: 'numeric', minute: '2-digit' })}<small>{plural(b.words, 'word')}</small></span>
          <Button size="sm" variant="secondary" loading={busy === b.name} disabled={!!busy} onClick={() => restore(b.name)}>Restore</Button></li>))}</ul>
    </Dialog>
  )
}

function Settings({ close }: { close: () => void }) {
  const { state, refresh, go, ask } = useActions()
  const toast = useToast()
  const { theme, textSize, library, synced, window: frame } = state.settings
  const set = (values: object) => post('/api/settings', values).then(refresh).catch((e) => toast(errorText(e), 'danger'))
  const choose = async () => {
    try {
      const { changed } = await post<{ changed: boolean }>('/api/library/choose')
      if (changed) { go({ name: 'home' }); await refresh() }
    } catch (e) { toast(errorText(e), 'danger') }
  }
  return (
    <Dialog open size="md" title="Settings" onOpenChange={(o) => !o && close()} footer={<Button onClick={close}>Done</Button>}>
      <div className="settings">
        <div className="setting"><span id="set-theme">Theme</span>
          <SegmentedControl<Theme> aria-labelledby="set-theme" value={theme} onChange={(v) => set({ theme: v })}
            options={[{ value: 'system', label: 'Same as Windows' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]} /></div>
        <div className="setting"><span id="set-size">Text size in documents</span>
          <SegmentedControl<TextSize> aria-labelledby="set-size" value={textSize} onChange={(v) => set({ textSize: v })}
            options={[{ value: 'small', label: 'Small' }, { value: 'medium', label: 'Medium' }, { value: 'large', label: 'Large' }]} /></div>
        <div className="setting"><span id="set-window">Window</span>
          <SegmentedControl<'windowed' | 'borderless'> aria-labelledby="set-window" value={frame} onChange={(v) => set({ window: v })}
            options={[{ value: 'borderless', label: 'Borderless' }, { value: 'windowed', label: 'Windowed' }]} /></div>
        <div className="setting setting-tall"><span>Library folder</span><code>{library}</code>
          {synced && <p className="cloud"><CloudAlert size={16} aria-hidden />This folder looks like it is synced to the cloud, so your documents may be uploaded.</p>}
          <div><Button size="sm" variant="secondary" onClick={choose}>Use another folder</Button>
            <Button size="sm" variant="ghost" icon={<FolderOpen size={15} />} onClick={() => post('/api/open', { what: 'library' })}>Open in File Explorer</Button></div>
          <small>Changing the folder does not move your documents.</small></div>
        <div className="about"><Mascot size={44} />
          <p>Marks {state.version}<br /><small>Free software under the GNU AGPL 3.0, without any warranty.</small></p>
          <Button size="sm" variant="secondary" onClick={() => ask({ kind: 'licenses' })}>Licenses</Button></div>
      </div>
    </Dialog>
  )
}

type Part = { name: string; version: string; license: string }

/** Marks, everything that is built into it, and the license text of each. */
function Licenses({ close }: { close: () => void }) {
  const { ask } = useActions()
  const [list, setList] = useState<{ source: string; parts: Part[] }>()
  const [open, setOpen] = useState<{ part: Part; text: string }>()
  const [error, setError] = useState('')
  const load = <T,>(use: (answer: T) => void, query = {}) => get<T>('/api/licenses', query).then(use, (e) => setError(errorText(e)))
  useEffect(() => { void load(setList) }, [])
  return (
    <Dialog open size="lg" title={open ? open.part.name : 'Licenses'} onOpenChange={(o) => !o && close()}
      description={open ? open.part.license : 'Marks is free software under the GNU AGPL 3.0. It comes without any warranty, and is made with the software below.'}
      footer={<><Button variant="ghost" icon={<ChevronLeft size={16} />} onClick={() => (open ? setOpen(undefined) : ask({ kind: 'settings' }))}>{open ? 'All licenses' : 'Settings'}</Button>
        {list?.source && !open && <Button variant="secondary" onClick={() => post('/api/open', { what: 'link', url: list.source })}>Source code</Button>}
        <Button onClick={close}>Done</Button></>}>
      {error && <p role="alert">{error}</p>}
      {open ? <pre className="license-text" tabIndex={0} aria-label={`License of ${open.part.name}`}>{open.text}</pre>
        : <ul className="licenses">{list?.parts.map((part, i) => (
          <li key={part.name + part.version}><button type="button" onClick={() => load<{ text: string }>(({ text }) => setOpen({ part, text }), { part: String(i) })}>
            <span>{part.name} <small>{part.version}</small></span><small>{part.license}</small><ChevronRight size={16} aria-hidden /></button></li>))}</ul>}
    </Dialog>
  )
}

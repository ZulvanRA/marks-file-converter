import { Ellipsis, FolderOpen, Star } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { DropdownMenu } from '@/components/ui/dropdown-menu-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { folderName, useActions, viewOf } from './actions'
import { errorText, plural, post, when, type MarkSummary } from './api'
import { Mascot, TypeIcon, type Mood } from './Mascot'
import { useToast } from './Toasts'
import { useTargets } from './Viewer'
import { SlideText } from './SlideText'

export function MarkRow({ mark, place }: { mark: MarkSummary; place?: boolean }) {
  const { go, ask, favorite } = useActions()
  const toast = useToast()
  const targets = useTargets()
  const text = mark.id.toLowerCase().endsWith('.md')
  return (
    <li className="row">
      <button type="button" className="row-main" onClick={() => go(viewOf(mark.id))}>
        <TypeIcon type={text ? 'md' : mark.type} />
        <span className="row-name">{mark.name}</span>
        {place && mark.folder && <span className="row-place">{mark.folder.split('/').join(' / ')}</span>}
      </button>
      <span className="row-type">{text && mark.type !== 'md' ? `${mark.type} to md` : mark.type}</span>
      <time>{when(mark.modified)}</time>
      <IconButton size="sm" className={mark.favorite ? 'is-favorite' : 'row-quiet'} pressed={mark.favorite}
        label={mark.favorite ? `Remove ${mark.name} from favorites` : `Add ${mark.name} to favorites`}
        icon={<Star size={15} fill={mark.favorite ? 'currentColor' : 'none'} />} onClick={() => favorite(mark)} />
      <DropdownMenu align="end" aria-label={`Actions for ${mark.name}`}
        trigger={({ triggerProps }) => <IconButton size="sm" label={`Actions for ${mark.name}`} icon={<Ellipsis size={16} />} {...triggerProps} />}
        items={[
          ...targets('', mark.id, text ? 'md' : mark.type),
          { label: 'Rename', divider: true, onSelect: () => ask({ kind: 'rename', mark }) },
          { label: 'Move to folder', onSelect: () => ask({ kind: 'move', mark }) },
          { label: 'Show in File Explorer', onSelect: () => void post('/api/open', { what: 'folder', path: mark.id }).catch((e) => toast(errorText(e), 'danger')) },
          { label: 'Delete', danger: true, divider: true, onSelect: () => ask({ kind: 'delete', mark }) },
        ]} />
    </li>
  )
}

function Nothing({ mood, title, text, children }: { mood: Mood; title: string; text: string; children?: React.ReactNode }) {
  return <div className="nothing"><Mascot size={112} mood={mood} follow /><h2>{title}</h2><p>{text}</p>{children}</div>
}

export function ListPage() {
  const { state, view, ask, pick, go, viewFolder } = useActions()
  if (view.name === 'favorites') {
    const marks = state.marks.filter((m) => m.favorite).sort((a, b) => a.name.localeCompare(b.name))
    return (
      <div className="page">
        <header className="page-head"><div><h1>Favorites</h1></div></header>
        {marks.length ? <ul className="rows">{marks.map((m) => <MarkRow key={m.id} mark={m} place />)}</ul>
          : <Nothing mood="idle" title="No favorites yet" text="Select the star next to a document to keep it here." />}
      </div>
    )
  }
  const folder = view.name === 'folder' ? view.folder : ''
  const marks = state.marks.filter((m) => m.folder === folder)
  const inside = state.folders.filter((f) => f.split('/').slice(0, -1).join('/') === folder)
  return (
    <div className="page">
      <header className="page-head">
        <div><h1>{folderName(folder)}</h1><p>{plural(marks.length, 'document')}</p></div>
        <Button variant="secondary" icon={<FolderOpen size={16} />} onClick={viewFolder}>Open a folder</Button>
        {folder && <DropdownMenu align="end" aria-label="Folder actions"
          trigger={({ triggerProps }) => <IconButton variant="secondary" label="Folder actions" icon={<Ellipsis size={16} />} {...triggerProps} />}
          items={[
            { label: 'Rename folder', onSelect: () => ask({ kind: 'rename-folder', folder }) },
            { label: 'Move folder', onSelect: () => ask({ kind: 'move-folder', folder }) },
            { label: 'Delete folder', danger: true, divider: true, onSelect: () => ask({ kind: 'delete-folder', folder }) },
          ]} />}
      </header>
      {inside.length > 0 && <ul className="folders">{inside.map((f) => (
        <li key={f}><button type="button" onClick={() => go({ name: 'folder', folder: f })}>
          <span className="folder-shape" aria-hidden /><SlideText text={folderName(f)} />
          <small>{state.marks.filter((m) => m.folder === f || m.folder.startsWith(`${f}/`)).length}</small>
        </button></li>))}</ul>}
      {marks.length ? <ul className="rows">{marks.map((m) => <MarkRow key={m.id} mark={m} />)}</ul>
        : !inside.length && <Nothing mood="wide" title="This folder is empty" text="Drop files here, or choose them from your computer.">
            <Button onClick={pick}>Add files</Button></Nothing>}
    </div>
  )
}

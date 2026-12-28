import { Ellipsis, FolderPlus, Star } from 'lucide-react'
import { Badge } from '@/components/ui/badge-clean'
import { Button } from '@/components/ui/button-clean'
import { DropdownMenu } from '@/components/ui/dropdown-menu-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { folderName, useActions } from './actions'
import { errorText, plural, post, when, type MarkSummary } from './api'
import { Mascot, type Mood } from './Mascot'
import { useToast } from './Toasts'

export function TypeMark({ type }: { type: string }) {
  const group = /^(pdf)$/.test(type) ? 'pdf' : /^doc/.test(type) ? 'word' : /^(xls|csv|tsv)/.test(type) ? 'sheet'
    : /^ppt/.test(type) ? 'slide' : /^(png|jpe?g|webp|bmp|tiff?)$/.test(type) ? 'image' : 'text'
  return <span className={`type type-${group}`} aria-hidden>{type.slice(0, 4)}</span>
}

export function MarkRow({ mark, place }: { mark: MarkSummary; place?: boolean }) {
  const { go, ask, favorite } = useActions()
  const toast = useToast()
  return (
    <li className="row">
      <button type="button" className="row-main" onClick={() => go({ name: 'mark', id: mark.id })}>
        <TypeMark type={mark.type} />
        <span className="row-name">{mark.name}</span>
        {place && mark.folder && <span className="row-place">{mark.folder.split('/').join(' / ')}</span>}
      </button>
      {mark.toReview > 0 && <Badge tone="warning">{mark.toReview} to review</Badge>}
      <time>{when(mark.modified)}</time>
      <IconButton size="sm" className={mark.favorite ? 'is-favorite' : 'row-quiet'} pressed={mark.favorite}
        label={mark.favorite ? `Remove ${mark.name} from favorites` : `Add ${mark.name} to favorites`}
        icon={<Star size={15} fill={mark.favorite ? 'currentColor' : 'none'} />} onClick={() => favorite(mark)} />
      <DropdownMenu align="end" aria-label={`Actions for ${mark.name}`}
        trigger={({ triggerProps }) => <IconButton size="sm" label={`Actions for ${mark.name}`} icon={<Ellipsis size={16} />} {...triggerProps} />}
        items={[
          { label: 'Rename', onSelect: () => ask({ kind: 'rename', mark }) },
          { label: 'Move to folder', onSelect: () => ask({ kind: 'move', mark }) },
          { label: 'Show in File Explorer', onSelect: () => void post('/api/open', { what: 'folder', id: mark.id }).catch((e) => toast(errorText(e), 'danger')) },
          { label: 'Delete', danger: true, divider: true, onSelect: () => ask({ kind: 'delete', mark }) },
        ]} />
    </li>
  )
}

function Nothing({ mood, title, text, children }: { mood: Mood; title: string; text: string; children?: React.ReactNode }) {
  return <div className="nothing"><Mascot size={112} mood={mood} follow /><h2>{title}</h2><p>{text}</p>{children}</div>
}

export function ListPage() {
  const { state, view, ask, pick, go } = useActions()
  if (view.name === 'favorites' || view.name === 'review') {
    const favorites = view.name === 'favorites'
    const marks = state.marks.filter((m) => (favorites ? m.favorite : m.toReview))
      .sort((a, b) => (favorites ? a.name.localeCompare(b.name) : b.toReview - a.toReview))
    return (
      <div className="page">
        <header className="page-head"><div>
          <h1>{favorites ? 'Favorites' : 'Needs review'}</h1>
          {!favorites && marks.length > 0 && <p>Pages read from scans and content that may be missing. Compare them with the original.</p>}
        </div></header>
        {marks.length ? <ul className="rows">{marks.map((m) => <MarkRow key={m.id} mark={m} place />)}</ul>
          : favorites
            ? <Nothing mood="idle" title="No favorites yet" text="Select the star next to a document to keep it here." />
            : <Nothing mood="happy" title="Nothing to review" text="Pages that Marks is not sure about will appear here." />}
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
        <Button variant="secondary" icon={<FolderPlus size={16} />} onClick={() => ask({ kind: 'new-folder', parent: folder })}>New folder</Button>
        {folder && <DropdownMenu align="end" aria-label="Folder actions"
          trigger={({ triggerProps }) => <IconButton variant="secondary" label="Folder actions" icon={<Ellipsis size={16} />} {...triggerProps} />}
          items={[
            { label: 'Rename folder', onSelect: () => ask({ kind: 'rename-folder', folder }) },
            { label: 'Delete folder', danger: true, divider: true, onSelect: () => ask({ kind: 'delete-folder', folder }) },
          ]} />}
      </header>
      {inside.length > 0 && <ul className="folders">{inside.map((f) => (
        <li key={f}><button type="button" onClick={() => go({ name: 'folder', folder: f })}>
          <span className="folder-shape" aria-hidden />{folderName(f)}
          <small>{state.marks.filter((m) => m.folder === f || m.folder.startsWith(`${f}/`)).length}</small>
        </button></li>))}</ul>}
      {marks.length ? <ul className="rows">{marks.map((m) => <MarkRow key={m.id} mark={m} />)}</ul>
        : !inside.length && <Nothing mood="wide" title="This folder is empty" text="Drop files here, or choose them from your computer.">
            <Button onClick={pick}>Add files</Button></Nothing>}
    </div>
  )
}

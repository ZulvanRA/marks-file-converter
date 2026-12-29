import { useEffect, useState } from 'react'
import { Ellipsis, X } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { DropdownMenu } from '@/components/ui/dropdown-menu-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { Skeleton } from '@/components/ui/skeleton-clean'
import { useActions } from './actions'
import { errorText, fileSize, get, plural, post, when, type Listing } from './api'
import { Mascot, TypeIcon } from './Mascot'
import { useToast } from './Toasts'
import { useTargets } from './Viewer'
import { SlideText } from './SlideText'

/** The documents in a folder of the computer. Marks only looks; nothing is copied or changed. */
export function OutsidePage({ root, path }: { root: string; path: string }) {
  const { go, refresh } = useActions()
  const toast = useToast()
  const targets = useTargets()
  const [data, setData] = useState<Listing | null>(null)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    let live = true
    const load = () => get<Listing>('/api/folder', { root, path })
      .then((d) => { if (live) { setData(d); setProblem('') } }).catch((e) => live && setProblem(errorText(e)))
    setData(null)
    void load()
    addEventListener('focus', load)
    return () => { live = false; removeEventListener('focus', load) }
  }, [root, path])
  const close = async () => {
    try { await post('/api/view/close', { root }); go({ name: 'home' }); await refresh() } catch (e) { toast(errorText(e), 'danger') }
  }
  const open = (what: 'file' | 'folder', file: string) => void post('/api/open', { what, root, path: file }).catch((e) => toast(errorText(e), 'danger'))

  if (problem) return <div className="nothing"><Mascot size={112} mood="sad" /><h2>This folder cannot be opened</h2><p>{problem}</p>
    <Button variant="secondary" onClick={close}>Remove from sidebar</Button></div>
  if (!data) return <div className="reader-wait"><Skeleton /><Skeleton /><Skeleton /></div>
  const parts = path ? path.split('/') : []
  return (
    <div className="page">
      <header className="page-head">
        <div>
          {parts.length > 0 && <nav className="crumbs" aria-label="Folders above">
            {[data.name, ...parts.slice(0, -1)].map((name, i) => (
              <button type="button" key={i} onClick={() => go({ name: 'outside', root, path: parts.slice(0, i).join('/') })}>{name}</button>))}</nav>}
          <h1>{parts.at(-1) ?? data.name}</h1>
          <p>{plural(data.files.length, 'document')}{data.other > 0 && `. ${plural(data.other, 'other file')} not shown`}</p>
        </div>
        <Button variant="secondary" icon={<X size={15} />} onClick={close}>Close folder</Button>
      </header>
      {data.folders.length > 0 && <ul className="folders">{data.folders.map((f) => (
        <li key={f.path}><button type="button" onClick={() => go({ name: 'outside', root, path: f.path })}><span className="folder-shape" aria-hidden /><SlideText text={f.name} /></button></li>))}</ul>}
      {data.files.length > 0 ? <ul className="rows">{data.files.map((f) => (
        <li className="row" key={f.path}>
          <button type="button" className="row-main" onClick={() => go({ name: 'file', root, path: f.path })}>
            <TypeIcon type={f.type} /><span className="row-name">{f.name}</span>
          </button>
          <span className="row-type">{f.type}</span>
          <span className="row-size">{fileSize(f.size)}</span>
          <time>{when(f.modified)}</time>
          <DropdownMenu align="end" aria-label={`Actions for ${f.name}`}
            trigger={({ triggerProps }) => <IconButton size="sm" label={`Actions for ${f.name}`} icon={<Ellipsis size={16} />} {...triggerProps} />}
            items={[
              ...targets(root, f.path, f.type),
              { label: 'Open in its own app', divider: true, onSelect: () => open('file', f.path) },
              { label: 'Show in File Explorer', onSelect: () => open('folder', f.path) },
            ]} />
        </li>))}</ul>
        : !data.folders.length && <div className="nothing"><Mascot size={112} mood="wide" /><h2>No documents here</h2><p>This folder has no files that Marks can read.</p></div>}
    </div>
  )
}

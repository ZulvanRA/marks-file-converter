import { useEffect, useMemo, useState } from 'react'
import { FileText, Folder, FolderOpen, House, ListChecks, Plus, Search, Settings, Star } from 'lucide-react'
import { Badge } from '@/components/ui/badge-clean'
import { Button } from '@/components/ui/button-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { Kbd } from '@/components/ui/kbd-clean'
import { TreeView, type TreeNode } from '@/components/ui/tree-view-clean'
import { useActions } from './actions'
import { Mascot } from './Mascot'

export function Sidebar() {
  const { state, view, go, ask, pick, search } = useActions()
  const review = state.marks.filter((m) => m.toReview).length

  const items = useMemo(() => {
    const folders = new Map<string, TreeNode>()
    const root: TreeNode[] = []
    const parent = (path: string) => folders.get(path.split('/').slice(0, -1).join('/'))?.children ?? root
    for (const path of state.folders) {
      const node: TreeNode = {
        id: `folder:${path}`, label: path.split('/').pop()!, children: [],
        icon: <Folder size={15} />, openIcon: <FolderOpen size={15} />,
      }
      folders.set(path, node)
      parent(path).push(node)
    }
    for (const m of state.marks)
      (folders.get(m.folder)?.children ?? root).push({ id: m.id, label: m.name, icon: <FileText size={15} /> })
    return root
  }, [state.folders, state.marks])

  const link = (name: 'home' | 'favorites' | 'review', label: string, icon: React.ReactNode, badge?: React.ReactNode) => (
    <button type="button" className="nav-link" aria-current={view.name === name ? 'page' : undefined} onClick={() => go({ name })}>
      {icon}<span>{label}</span>{badge}
    </button>
  )
  const selected = view.name === 'mark' ? view.id : view.name === 'folder' ? `folder:${view.folder}` : null

  // Open the folders around the document that is shown.
  const [expanded, setExpanded] = useState<string[]>([])
  useEffect(() => {
    if (!selected) return
    const parts = selected.replace(/^folder:/, '').split('/').slice(0, -1)
    const around = parts.map((_, i) => `folder:${parts.slice(0, i + 1).join('/')}`)
    setExpanded((now) => (around.every((f) => now.includes(f)) ? now : [...new Set([...now, ...around])]))
  }, [selected])

  return (
    <aside className="sidebar">
      <div className="brand"><Mascot size={30} /><span>Marks</span></div>
      <Button className="add" icon={<Plus size={16} />} onClick={pick}>Add files</Button>
      <nav aria-label="Main">
        <button type="button" className="nav-link" onClick={search}>
          <Search size={16} /><span>Search</span><Kbd keys={['Ctrl', 'K']} platform="other" />
        </button>
        {link('home', 'Home', <House size={16} />)}
        {link('favorites', 'Favorites', <Star size={16} />)}
        {link('review', 'Needs review', <ListChecks size={16} />, review > 0 && <Badge tone="warning" count={review} />)}
      </nav>
      <div className="library-head">
        <button type="button" onClick={() => go({ name: 'folder', folder: '' })}
          aria-current={view.name === 'folder' && !view.folder ? 'page' : undefined}>Library</button>
        <IconButton size="sm" label="New folder" icon={<Plus size={15} />} onClick={() => ask({ kind: 'new-folder', parent: '' })} />
      </div>
      <div className="library-tree">
        {items.length
          ? <TreeView aria-label="Library" items={items} selected={selected} expanded={expanded} onExpandedChange={setExpanded} emptyText="No documents"
              onSelect={(id) => go(id.startsWith('folder:') ? { name: 'folder', folder: id.slice(7) } : { name: 'mark', id })} />
          : <p>Documents you add appear here.</p>}
      </div>
      <button type="button" className="nav-link" onClick={() => ask({ kind: 'settings' })}>
        <Settings size={16} /><span>Settings</span>
      </button>
    </aside>
  )
}

import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { ChevronDown, Folder, FolderOpen, House, LibraryBig, PanelLeft, Plus, Search, Settings, Star } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { DropdownMenu, type DropdownMenuItem } from '@/components/ui/dropdown-menu-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { Kbd } from '@/components/ui/kbd-clean'
import { Tooltip } from '@/components/ui/tooltip-clean'
import { TreeView, type TreeNode } from '@/components/ui/tree-view-clean'
import { useActions, viewOf } from './actions'
import { TARGET_NAMES } from './api'
import { iconType, MAIN, toolName } from './Home'
import { Mascot, TypeIcon } from './Mascot'

export function Sidebar() {
  const { state, view, go, ask, pick, search, viewFolder, set } = useActions()
  const wide = state.settings.sidebar
  const adding = `Add files as ${TARGET_NAMES[state.settings.target]}`
  const types: DropdownMenuItem[] = [
    ...([...MAIN, 'images'] as const).map((t) => ({
      label: toolName(t), logo: <TypeIcon type={iconType(t)} size={18} />, checked: state.settings.target === t, onSelect: () => set({ target: t }) })),
    ...(['scan', 'compress'] as const).map((t, i) => ({
      label: toolName(t), logo: <TypeIcon type={t} size={18} />, divider: !i, onSelect: () => go({ name: t }) })),
  ]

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
      (folders.get(m.folder)?.children ?? root).push({ id: m.id, label: m.name, icon: <TypeIcon type={m.id.endsWith('.md') ? 'md' : m.type} size={17} /> })
    return root
  }, [state.folders, state.marks])

  const selected = view.name === 'mark' ? view.id : view.name === 'file' && !view.root ? view.path
    : view.name === 'folder' ? `folder:${view.folder}` : null
  // Open the folders around the document that is shown.
  const [expanded, setExpanded] = useState<string[]>([])
  useEffect(() => {
    if (!selected) return
    const parts = selected.replace(/^folder:/, '').split('/').slice(0, -1)
    const around = parts.map((_, i) => `folder:${parts.slice(0, i + 1).join('/')}`)
    setExpanded((now) => (around.every((f) => now.includes(f)) ? now : [...new Set([...now, ...around])]))
  }, [selected])

  const link = (label: string, icon: ReactNode, run: () => void, current = false, end?: ReactNode) => {
    const button = (
      <button type="button" className="nav-link" aria-label={wide ? undefined : label} aria-current={current ? 'page' : undefined} onClick={run}>
        {icon}{wide && <><span>{label}</span>{end}</>}
      </button>
    )
    return wide ? button : <Tooltip content={label} side="right">{button}</Tooltip>
  }
  const outside = view.name === 'outside' || view.name === 'file' ? view.root : ''
  const toggle = (
    <Tooltip content={wide ? 'Close sidebar' : 'Open sidebar'} shortcut="Ctrl B" side={wide ? 'bottom' : 'right'}>
      <IconButton label={wide ? 'Close sidebar' : 'Open sidebar'} aria-expanded={wide} icon={<PanelLeft size={16} />} onClick={() => set({ sidebar: !wide })} />
    </Tooltip>
  )
  return (
    <aside className="sidebar" data-wide={wide || undefined} aria-label="Sidebar">
      <div className="brand">{wide && <><Mascot size={28} /><span>Marks</span></>}{toggle}</div>
      {!wide && <button type="button" className="brand-small" aria-label="Marks, go to Home" onClick={() => go({ name: 'home' })}><Mascot size={30} /></button>}
      <div className="add">
        {wide ? <Button onClick={pick}>{adding}</Button>
          : <Tooltip content={adding} side="right"><IconButton variant="primary" label={adding} icon={<Plus size={16} />} onClick={pick} /></Tooltip>}
        <DropdownMenu title="Add files as" align={wide ? 'end' : 'start'} width={200} items={types}
          trigger={({ triggerProps }) => <IconButton variant={wide ? 'primary' : 'ghost'} label="Change what files turn into" icon={<ChevronDown size={16} />} {...triggerProps} />} />
      </div>
      <nav aria-label="Main">
        {link('Search', <Search size={16} />, search, false, <Kbd keys={['Ctrl', 'K']} platform="other" />)}
        {link('Home', <House size={16} />, () => go({ name: 'home' }), view.name === 'home' || view.name === 'scan' || view.name === 'compress')}
        {link('Favorites', <Star size={16} />, () => go({ name: 'favorites' }), view.name === 'favorites')}
        {link('Library', <LibraryBig size={16} />, () => go({ name: 'folder', folder: '' }), view.name === 'folder' && !view.folder)}
        {link('Open a folder', <FolderOpen size={16} />, viewFolder, !wide && !!outside)}
      </nav>
      <div className="sidebar-lists">
        {wide && state.views.length > 0 && <section>
          <h2>On this computer</h2>
          {state.views.map((v) => (
            <button type="button" key={v.root} className="nav-link" title={v.path} aria-current={outside === v.root ? 'page' : undefined}
              onClick={() => go({ name: 'outside', root: v.root, path: '' })}><Folder size={16} /><span>{v.name}</span></button>))}
        </section>}
        {wide && <section className="library-tree">
          <h2>Library</h2>
          {items.length
            ? <TreeView aria-label="Library" items={items} selected={selected} expanded={expanded} onExpandedChange={setExpanded} emptyText="No documents"
                onSelect={(id) => go(viewOf(id))} />
            : <p>Documents you add appear here.</p>}
        </section>}
      </div>
      {link('Settings', <Settings size={16} />, () => ask({ kind: 'settings' }))}
    </aside>
  )
}

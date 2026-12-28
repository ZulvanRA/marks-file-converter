import { ClipboardPaste, FolderInput } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { Kbd } from '@/components/ui/kbd-clean'
import { useActions } from './actions'
import { isActive } from './api'
import { Mascot } from './Mascot'
import { MarkRow } from './MarkList'

export function Home({ dragging, pickFolder }: { dragging: boolean; pickFolder: () => void }) {
  const { state, pick } = useActions()
  const busy = state.conversions.some(isActive)
  const recent = state.recent.map((id) => state.marks.find((m) => m.id === id)).filter((m) => !!m)
  const newest = state.marks.filter((m) => !recent.includes(m)).sort((a, b) => b.modified - a.modified)
  const shown = [...recent, ...newest].slice(0, 8)
  return (
    <div className="page home">
      <section className="sky" data-dragging={dragging || undefined}>
        <Mascot size={148} follow mood={dragging ? 'wide' : busy ? 'working' : 'idle'} />
        <div className="sky-text">
          <h1>{dragging ? 'Drop them here' : busy ? 'Reading your files' : 'Turn any file into Markdown'}</h1>
          <p>PDF, Word, Excel, PowerPoint, web pages, books, photos and scans. Everything stays on this computer.</p>
          <div className="sky-actions">
            <Button size="lg" onClick={pick}>Add files</Button>
            <Button size="lg" variant="secondary" icon={<FolderInput size={16} />} onClick={pickFolder}>Add a folder</Button>
          </div>
          <p className="sky-hint"><ClipboardPaste size={14} aria-hidden /> Or paste a screenshot with <Kbd keys={['Ctrl', 'V']} platform="other" /></p>
        </div>
      </section>
      {shown.length > 0 && (
        <section>
          <h2>Recent</h2>
          <ul className="rows">{shown.map((m) => <MarkRow key={m.id} mark={m} place />)}</ul>
        </section>
      )}
    </div>
  )
}

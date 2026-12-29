import { ClipboardPaste, FolderInput } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { Kbd } from '@/components/ui/kbd-clean'
import { SegmentedControl } from '@/components/ui/segmented-control-clean'
import { useActions } from './actions'
import { isActive, TARGET_NAMES, type Target } from './api'
import { Mascot, toneOf, TypeIcon } from './Mascot'
import { MarkRow } from './MarkList'
import { Reading, ReadingWait, ScanHero, useScanned, type Picture } from './Scan'

const ABOUT: Record<Target, string> = {
  markdown: 'PDF, Word, Excel, PowerPoint, web pages, books, photos and scans.',
  pdf: 'Word, Excel, PowerPoint, web pages, books, text and photos. Put several in one PDF if you like.',
  excel: 'Tables from PDF, Word, PowerPoint, web pages and scans. Each table gets its own sheet.',
  images: 'Every page of a document becomes a PNG picture.',
}
export const iconType = (target: Target) => (target === 'markdown' ? 'md' : target)

type Tool = Target | 'scan'
export const toolName = (t: Tool) => (t === 'scan' ? 'Image to text' : t === 'images' ? 'Page images' : TARGET_NAMES[t])

/** The tools side by side: what files turn into, and Image to text. */
export function Home({ dragging, pickFolder, picture, setPicture, choosePicture }: {
  dragging: boolean; pickFolder: () => void; picture: Picture | null; setPicture: (p: Picture | null) => void; choosePicture: () => void
}) {
  const { state, view, go, pick, set } = useActions()
  const scanning = view.name === 'scan'
  const { found, problem } = useScanned(picture)
  const target = state.settings.target
  const busy = state.conversions.some(isActive)
  const recent = state.recent.map((id) => state.marks.find((m) => m.id === id)).filter((m) => !!m)
  const newest = state.marks.filter((m) => !recent.includes(m)).sort((a, b) => b.modified - a.modified)
  const shown = [...recent, ...newest].slice(0, 8)
  if (scanning && picture && found) return <Reading key={picture.id} found={found} choose={choosePicture} close={() => setPicture(null)} />
  if (scanning && picture && !problem) return <ReadingWait />
  const choose = (tool: Tool) => {
    if (tool !== 'scan') set({ target: tool })
    go({ name: tool === 'scan' ? 'scan' : 'home' })
  }
  return (
    <div className="page home">
      <div className="targets"><SegmentedControl<Tool> aria-label="What to do" variant="tray" size="lg" value={scanning ? 'scan' : target} onChange={choose}
        options={(['markdown', 'pdf', 'excel', 'images', 'scan'] as const).map((t) => ({
          value: t, label: toolName(t), icon: <TypeIcon type={t === 'scan' ? t : iconType(t)} size={18} /> }))} /></div>
      {scanning ? <ScanHero problem={problem} choose={choosePicture} dragging={dragging} /> : <section className="hero" data-dragging={dragging || undefined} data-tone={toneOf(iconType(target))}>
        <Mascot size={148} follow tone={toneOf(iconType(target))} mood={dragging ? 'wide' : busy ? 'working' : 'idle'} />
        <div className="hero-text">
          <h1>{dragging ? 'Drop them here' : busy ? 'Reading your files' : `Turn any file into ${TARGET_NAMES[target]}`}</h1>
          <p>{ABOUT[target]} Everything stays on this computer.</p>
          <div className="hero-actions">
            <Button size="lg" onClick={pick}>Add files</Button>
            <Button size="lg" variant="secondary" icon={<FolderInput size={16} />} onClick={pickFolder}>Convert a folder</Button>
          </div>
          {target !== 'images' && <p className="hero-hint"><ClipboardPaste size={14} aria-hidden /> Or paste a screenshot with <Kbd keys={['Ctrl', 'V']} platform="other" /></p>}
        </div>
      </section>}
      {!scanning && shown.length > 0 && (
        <section>
          <h2>Recent</h2>
          <ul className="rows">{shown.map((m) => <MarkRow key={m.id} mark={m} place />)}</ul>
        </section>
      )}
    </div>
  )
}

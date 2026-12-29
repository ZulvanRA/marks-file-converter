import { useState } from 'react'
import { ChevronDown, ClipboardPaste, FolderInput } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { DropdownMenu } from '@/components/ui/dropdown-menu-clean'
import { Kbd } from '@/components/ui/kbd-clean'
import { SegmentedControl } from '@/components/ui/segmented-control-clean'
import { useActions } from './actions'
import { Compress, CompressHero } from './Compress'
import { isActive, TARGET_NAMES, type Target } from './api'
import { Mascot, toneOf, TypeIcon } from './Mascot'
import { MarkRow } from './MarkList'
import { Reading, ReadingWait, ScanHero, useScanned, type Picture } from './Scan'

const ABOUT: Record<Target, string> = {
  markdown: 'PDF, Word, Excel, PowerPoint, web pages, books, photos and scans.',
  pdf: 'Word, Excel, PowerPoint, web pages, books, text and photos. Put several in one PDF if you like.',
  word: 'A document you can edit, from PDF, PowerPoint, web pages, photos and scans. The layout becomes simpler.',
  excel: 'Tables from PDF, Word, PowerPoint, web pages and scans. Each table gets its own sheet.',
  images: 'Every page of a document becomes a PNG picture.',
}
export const iconType = (target: Target) => (target === 'markdown' ? 'md' : target === 'word' ? 'docx' : target)

type Tool = Target | 'scan' | 'compress'
/** What most people come for, and the tools behind the menu next to it. */
export const MAIN = ['markdown', 'pdf', 'word', 'excel'] as const
const MORE = ['images', 'scan', 'compress'] as const
const toolIcon = (t: Tool) => (t === 'scan' || t === 'compress' ? t : iconType(t))
export const toolName = (t: Tool) => (t === 'scan' ? 'Image to text' : t === 'compress' ? 'Compress' : t === 'images' ? 'Page images' : TARGET_NAMES[t])

/** What files turn into, side by side, with the other tools in a menu. */
export function Home({ dragging, pickFolder, picture, setPicture, choosePicture, bulky, setBulky, chooseBulky }: {
  dragging: boolean; pickFolder: () => void; picture: Picture | null; setPicture: (p: Picture | null) => void; choosePicture: () => void
  bulky: Picture | null; setBulky: (p: Picture | null) => void; chooseBulky: () => void
}) {
  const { state, view, go, pick, set } = useActions()
  const scanning = view.name === 'scan'
  const [failed, setFailed] = useState<{ id: string; problem: string } | null>(null)      // in Compress
  const { found, problem } = useScanned(picture)
  const target = state.settings.target
  const busy = state.conversions.some(isActive)
  const recent = state.recent.map((id) => state.marks.find((m) => m.id === id)).filter((m) => !!m)
  const newest = state.marks.filter((m) => !recent.includes(m)).sort((a, b) => b.modified - a.modified)
  const shown = [...recent, ...newest].slice(0, 8)
  if (scanning && picture && found) return <Reading key={picture.id} found={found} choose={choosePicture} close={() => setPicture(null)} />
  if (scanning && picture && !problem) return <ReadingWait />
  const wrong = failed && failed.id === bulky?.id ? failed.problem : ''
  if (view.name === 'compress' && bulky && !wrong)
    return <Compress key={bulky.id} picture={bulky} choose={chooseBulky} close={() => setBulky(null)} fail={(problem) => setFailed({ id: bulky.id, problem })} />
  const tool: Tool = view.name === 'scan' || view.name === 'compress' ? view.name : target
  const other = MORE.find((t) => t === tool)
  const choose = (tool: Tool) => {
    if (tool === 'scan' || tool === 'compress') return go({ name: tool })
    set({ target: tool })
    go({ name: 'home' })
  }
  return (
    <div className="page home">
      <div className="targets"><SegmentedControl<Tool> aria-label="What to do" variant="tray" size="lg" value={tool} onChange={choose}
        options={MAIN.map((t) => ({ value: t, label: toolName(t), icon: <TypeIcon type={toolIcon(t)} size={18} /> }))} />
        <DropdownMenu title="More tools" align="end" width={200} items={MORE.map((t) => ({
          label: toolName(t), logo: <TypeIcon type={toolIcon(t)} size={18} />, checked: tool === t, onSelect: () => choose(t) }))}
          trigger={({ triggerProps }) => (
            <button type="button" className="targets-more" data-active={!!other || undefined} aria-label={other ? `More tools, ${toolName(other)} is open` : 'More tools'} {...triggerProps}>
              {other && <TypeIcon type={toolIcon(other)} size={18} />}<span>{other ? toolName(other) : 'More'}</span><ChevronDown size={16} aria-hidden /></button>)} /></div>
      {scanning ? <ScanHero problem={problem} choose={choosePicture} dragging={dragging} />
        : tool === 'compress' ? <CompressHero problem={wrong} choose={chooseBulky} dragging={dragging} /> : <section className="hero" data-dragging={dragging || undefined} data-tone={toneOf(iconType(target))}>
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
      {!scanning && tool !== 'compress' && shown.length > 0 && (
        <section>
          <h2>Recent</h2>
          <ul className="rows">{shown.map((m) => <MarkRow key={m.id} mark={m} place />)}</ul>
        </section>
      )}
    </div>
  )
}

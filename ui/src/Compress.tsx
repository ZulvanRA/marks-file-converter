import { useEffect, useState } from 'react'
import { ArrowRight, ClipboardPaste, FilePlus2, X } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { Kbd } from '@/components/ui/kbd-clean'
import { SegmentedControl } from '@/components/ui/segmented-control-clean'
import { Spinner } from '@/components/ui/spinner-clean'
import { useActions } from './actions'
import { errorText, fileSize, openCompress, post, type Bulky, type Level, type Shrunk } from './api'
import { Mascot, TypeIcon } from './Mascot'
import type { Picture } from './Scan'
import { useToast } from './Toasts'
import { PageList } from './PageList'
import { PageImage } from './Waiting'

export const COMPRESSIBLE = '.pdf,.jpg,.jpeg,.png,.webp,.bmp'
export const canCompress = (name: string) => COMPRESSIBLE.split(',').some((t) => name.toLowerCase().endsWith(t))

const LEVELS: { value: Level; label: string; about: string }[] = [
  { value: 'small', label: 'Smaller file', about: 'For email and upload forms. Photos lose some detail.' },
  { value: 'balanced', label: 'Balanced', about: 'Much smaller, and hard to tell apart on a screen.' },
  { value: 'best', label: 'Best quality', about: 'For printing. Saves the least.' },
]

/** The file on show and what was found out about it. It stays while the user looks at other pages. */
const memory: { id?: string; file?: Bulky; level: Level; results: Partial<Record<Level, Shrunk>>; saved: Level[] } = { level: 'balanced', results: {}, saved: [] }

export function CompressHero({ problem, choose, dragging }: { problem?: string; choose: () => void; dragging: boolean }) {
  return (
    <section className="hero" data-dragging={dragging || undefined}>
      <Mascot size={148} follow tone="teal" mood={problem ? 'sad' : dragging ? 'wide' : 'idle'} />
      <div className="hero-text">
        <h1>{dragging ? 'Drop it here' : problem ? 'That file did not work' : 'Make a file smaller'}</h1>
        <p>{problem || 'PDF, JPG, PNG, WebP and BMP. Compare it with the original before you save. Everything stays on this computer.'}</p>
        <div className="hero-actions"><Button size="lg" onClick={choose}>Choose a file</Button></div>
        <p className="hero-hint"><ClipboardPaste size={14} aria-hidden /> Or paste a screenshot with <Kbd keys={['Ctrl', 'V']} platform="other" /></p>
      </div>
    </section>
  )
}

export function Compress({ picture, choose, close, fail }: { picture: Picture; choose: () => void; close: () => void; fail: (problem: string) => void }) {
  const [file, setFile] = useState(memory.id === picture.id ? memory.file : undefined)
  useEffect(() => {
    if (memory.id === picture.id && memory.file) return
    let live = true
    openCompress(picture).then((found) => {
      if (!live) return
      Object.assign(memory, { id: picture.id, file: found, results: {}, saved: [] })
      setFile(found)
    }).catch((e) => live && fail(errorText(e)))
    return () => { live = false }
  }, [picture]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!file) return <div className="nothing" role="status"><Mascot size={112} mood="working" tone="teal" /><h2>Opening the file</h2></div>
  return <Compare file={file} choose={choose} close={() => { memory.file = undefined; void post('/api/compress/close', { key: file.key }).catch(() => {}); close() }} />
}

function Compare({ file, choose, close }: { file: Bulky; choose: () => void; close: () => void }) {
  const { refresh } = useActions()
  const toast = useToast()
  const [level, setLevel] = useState(memory.level)
  const [results, setResults] = useState(memory.results)
  const [saved, setSaved] = useState(memory.saved)
  const [side, setSide] = useState<'original' | 'smaller'>('smaller')
  const [problem, setProblem] = useState('')
  const [saving, setSaving] = useState(false)
  const result = results[level]
  useEffect(() => {
    memory.level = level
    setProblem('')
    if (memory.results[level]) return
    let live = true
    post<Shrunk>('/api/compress/run', { key: file.key, level }).then((found) => {
      if (memory.file !== file) return
      memory.results = { ...memory.results, [level]: found }
      if (live) setResults(memory.results)
    }).catch((e) => live && setProblem(errorText(e)))
    return () => { live = false }
  }, [file, level])

  const smaller = !!result?.smaller
  const shown = side === 'smaller' && smaller ? level : 'original'
  const source = `/compress/${file.key}/${shown}`
  const save = async (where: 'library' | 'file') => {
    setSaving(true)
    try {
      const { id, saved: place } = await post<{ id?: string; saved?: string | null }>('/api/compress/save', { key: file.key, level, where })
      if (id) {
        memory.saved = [...memory.saved, level]
        setSaved(memory.saved)
        toast(`Saved to your Library as ${id.split('/').pop()}`)
        await refresh()
      } else if (place) toast(`Saved as ${place.split(/[\\/]/).pop()}`)
    } catch (e) { toast(errorText(e), 'danger') }
    setSaving(false)
  }
  return (
    <div className="reader shrink">
      <header className="reader-head file-head">
        <TypeIcon type="compress" size={32} />
        <div className="reader-title"><h1 title={file.name}>{file.name}</h1><p>The original file stays as it is</p></div>
        <div className="reader-tools">
          <Button variant="secondary" icon={<FilePlus2 size={15} />} onClick={choose}>Open another</Button>
          <IconButton label="Close file" icon={<X size={16} />} onClick={close} />
        </div>
      </header>
      <div className="shrink-panel">
        <div className="shrink-level">
          <SegmentedControl<Level> aria-label="How small" value={level} onChange={setLevel} options={LEVELS.map(({ value, label }) => ({ value, label }))} />
          <p>{LEVELS.find((l) => l.value === level)!.about}</p>
        </div>
        <div className="shrink-size" role="status">
          {problem ? <p className="shrink-problem">{problem}</p>
            : !result ? <p><Spinner size={16} /> Making it smaller</p>
            : smaller ? <><strong>{fileSize(result.before)} <ArrowRight size={16} aria-label="to" /> {fileSize(result.after)}</strong><p>{Math.round((1 - result.after / result.before) * 100)}% smaller</p></>
            : <><strong>{fileSize(result.before)}</strong><p>Already small. There is nothing to save at this setting.</p></>}
        </div>
        <div className="shrink-save">
          <Button variant="secondary" disabled={!smaller || saving} onClick={() => save('file')}>Save as</Button>
          <Button disabled={!smaller || saving || saved.includes(level)} onClick={() => save('library')}>{saved.includes(level) ? 'Saved to Library' : 'Save to Library'}</Button>
        </div>
      </div>
      <div className="shrink-view">
        <div className="shrink-side"><SegmentedControl aria-label="What to show" size="sm" value={shown === 'original' ? 'original' : 'smaller'} onChange={setSide}
          options={[{ value: 'original', label: 'Original' }, { value: 'smaller', label: 'Compressed', disabled: !smaller }]} /></div>
        <div className="original" tabIndex={0} role="region" aria-label={shown === 'original' ? 'Original' : 'Compressed'}>
          {file.pages.length ? <PageList sizes={file.pages} page={(i) => (
            <figure key={i}><PageImage size={file.pages[i]} alt={`Page ${i + 1}`} src={`${source}?n=${i + 1}`} />
              {file.pages.length > 1 && <figcaption>{i + 1}</figcaption>}</figure>
          )} /> : <figure><img alt={file.name} src={source} /></figure>}
        </div>
      </div>
    </div>
  )
}

import { useEffect, useState } from 'react'
import { ChevronDown, ChevronUp, CircleAlert, CircleCheck, CircleSlash, Clock, Copy, X } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { IconButton } from '@/components/ui/icon-button-clean'
import { Spinner } from '@/components/ui/spinner-clean'
import { useActions, viewOf } from './actions'
import { errorText, isActive, plural, post, TARGET_NAMES, type Conversion } from './api'
import { Mascot } from './Mascot'
import { useToast } from './Toasts'

const ICONS = {
  queued: <Clock size={16} />, converting: <Spinner size={16} />, done: <CircleCheck size={16} />,
  duplicate: <Copy size={16} />, failed: <CircleAlert size={16} />, stopped: <CircleSlash size={16} />,
}

/** The files being converted, and how each one ended. */
export function Tray({ poll, edit }: { poll: () => void; edit: (id: string) => (() => void) | undefined }) {
  const { state, go } = useActions()
  const toast = useToast()
  const [open, setOpen] = useState(true)
  const items = state.conversions
  const active = items.filter(isActive)
  const failed = items.filter((i) => i.status === 'failed').length
  const act = (action: string, body = {}) => post(`/api/conversion/${action}`, body).catch((e) => toast(errorText(e), 'danger')).finally(poll)
  const quiet = items.length > 0 && !active.length && items.every((i) => i.status === 'done')
  useEffect(() => {
    if (!quiet) return
    const timer = setTimeout(() => void act('clear'), 8000)
    return () => clearTimeout(timer)
  }, [quiet, items.length]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!items.length) return null
  const title = active.length ? `Converting ${plural(active.length, 'file')}`
    : failed ? `${plural(failed, 'file')} could not be converted` : `${plural(items.length, 'file')} finished`
  const line = (i: Conversion) =>
    i.status === 'queued' ? (i.parts > 1 ? `Waiting to combine ${i.parts} files` : `Waiting to become ${TARGET_NAMES[i.target]}`) : i.status === 'done' ? i.message || `${i.parts > 1 ? `${i.parts} files in one ` : ''}${i.target === 'images' ? 'Pictures' : TARGET_NAMES[i.target]} added to your Library` : i.message
  return (
    <section className="tray" aria-label="Conversions">
      <header>
        <Mascot size={34} mood={active.length ? 'working' : failed ? 'sad' : 'happy'} />
        <strong aria-live="polite">{title}</strong>
        <IconButton size="sm" label={open ? 'Hide list' : 'Show list'} icon={open ? <ChevronDown size={16} /> : <ChevronUp size={16} />} onClick={() => setOpen(!open)} />
        {!active.length && <IconButton size="sm" label="Close" icon={<X size={16} />} onClick={() => act('clear')} />}
      </header>
      {open && <ul>{items.map((i) => (
        <li key={i.id} data-status={i.status}>
          {ICONS[i.status]}
          <div><span title={i.name}>{i.name}</span><small>{line(i)}</small></div>
          {isActive(i) && <Button size="sm" variant="ghost" onClick={() => act('stop', { id: i.id })}>Stop</Button>}
          {i.status === 'duplicate' && <Button size="sm" variant="ghost" onClick={() => act('retry', { id: i.id })}>Add anyway</Button>}
          {i.status === 'stopped' && <Button size="sm" variant="ghost" onClick={() => act('retry', { id: i.id })}>Convert</Button>}
          {(i.status === 'failed' || i.status === 'stopped') && edit(i.id) && <Button size="sm" variant="ghost" onClick={edit(i.id)}>Edit files</Button>}
          {i.mark && <Button size="sm" variant="secondary" onClick={() => go(viewOf(i.mark!))}>Open</Button>}
        </li>))}</ul>}
    </section>
  )
}

import { useEffect, useState } from 'react'
import { Copy, Minus, Square, X } from 'lucide-react'
import { post } from './api'

type Do = 'minimize' | 'maximize' | 'close' | 'look'

/** The bar of a borderless window: drag it to move the window, double-click it to maximize. */
export function Titlebar() {
  const [full, setFull] = useState(false)
  const act = (what: Do) => post<{ maximized: boolean }>('/api/window', { do: what }).then((w) => setFull(w.maximized)).catch(() => {})
  useEffect(() => {
    let timer = 0
    const look = () => { clearTimeout(timer); timer = window.setTimeout(() => void act('look'), 120) }
    look()
    addEventListener('resize', look)              // also after Windows itself changed the size
    return () => { clearTimeout(timer); removeEventListener('resize', look) }
  }, [])
  return (
    <div className="titlebar" role="group" aria-label="Window">
      <button type="button" aria-label="Minimize" title="Minimize" onClick={() => act('minimize')}><Minus size={15} /></button>
      <button type="button" aria-label={full ? 'Restore' : 'Maximize'} title={full ? 'Restore' : 'Maximize'} onClick={() => act('maximize')}>{full ? <Copy size={13} className="flip" /> : <Square size={12} />}</button>
      <button type="button" className="titlebar-close" aria-label="Close" title="Close" onClick={() => act('close')}><X size={16} /></button>
    </div>
  )
}

import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react'
import { CircleAlert, CircleCheck, X } from 'lucide-react'
import { IconButton } from '@/components/ui/icon-button-clean'

type Tone = 'success' | 'danger'
type Toast = { id: number; text: string; tone: Tone; leaving?: boolean }
const Context = createContext<(text: string, tone?: Tone) => void>(() => {})
export const useToast = () => useContext(Context)

export function Toasts({ children }: { children: ReactNode }) {
  const [list, setList] = useState<Toast[]>([])
  const next = useRef(1)
  const close = useCallback((id: number) => {
    setList((l) => l.map((t) => (t.id === id ? { ...t, leaving: true } : t)))
    setTimeout(() => setList((l) => l.filter((t) => t.id !== id)), 200)       // as long as the way out in app.css
  }, [])
  const show = useCallback((text: string, tone: Tone = 'success') => {
    const id = next.current++
    setList((l) => [...l.filter((t) => t.text !== text).slice(-2), { id, text, tone }])
    setTimeout(() => close(id), tone === 'danger' ? 9000 : 3500)
  }, [close])
  return (
    <Context.Provider value={show}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {list.map((t) => (
          <div key={t.id} className={`toast toast-${t.tone}`} data-leaving={t.leaving || undefined}>
            {t.tone === 'danger' ? <CircleAlert size={16} aria-hidden /> : <CircleCheck size={16} aria-hidden />}
            <span>{t.text}</span>
            <IconButton size="sm" label="Dismiss" icon={<X size={14} />} onClick={() => close(t.id)} />
          </div>
        ))}
      </div>
    </Context.Provider>
  )
}

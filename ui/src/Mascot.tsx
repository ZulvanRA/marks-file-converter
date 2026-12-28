import { useEffect, useId, useRef } from 'react'

export type Mood = 'idle' | 'wide' | 'working' | 'happy' | 'sad'

/** The Marks mascot: a sheet of paper that looks around. */
export function Mascot({ mood = 'idle', size = 96, follow = false, className = '' }: {
  mood?: Mood; size?: number; follow?: boolean; className?: string
}) {
  const id = useId().replace(/[^\w-]/g, '')
  const root = useRef<SVGSVGElement>(null)

  useEffect(() => {
    if (!follow || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const look = (e: PointerEvent) => {
      const box = root.current?.getBoundingClientRect()
      if (!box) return
      const x = e.clientX - box.left - box.width / 2
      const y = e.clientY - box.top - box.height * 0.56
      const far = Math.hypot(x, y) || 1
      const reach = Math.min(far / 60, 1) * 5
      root.current!.style.setProperty('--look-x', `${(x / far) * reach}px`)
      root.current!.style.setProperty('--look-y', `${(y / far) * reach * 0.8}px`)
    }
    addEventListener('pointermove', look, { passive: true })
    return () => removeEventListener('pointermove', look)
  }, [follow])

  const round = mood === 'wide' || mood === 'working'
  return (
    <svg ref={root} className={`mascot mascot-${mood} ${className}`} width={size * 0.84} height={size}
      viewBox="0 0 126 150" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id={`${id}b`} x1="0" y1="0" x2="0.75" y2="1">
          <stop offset="0" stopColor="#0c9bf8" />
          <stop offset="0.45" stopColor="#4fb6fc" />
          <stop offset="1" stopColor="#b9e2ff" />
        </linearGradient>
        <radialGradient id={`${id}g`} cx="0.5" cy="0.62" r="0.62">
          <stop offset="0" stopColor="#fff" stopOpacity="0" />
          <stop offset="0.72" stopColor="#fff" stopOpacity="0" />
          <stop offset="1" stopColor="#fff" stopOpacity="0.5" />
        </radialGradient>
        <linearGradient id={`${id}f`} x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#f2faff" />
          <stop offset="1" stopColor="#a8dbff" />
        </linearGradient>
        <clipPath id={`${id}l`}>
          {mood === 'sad' ? <path d="M10 78 L66 62 V130 H10Z" /> : <rect x="0" y="40" width="66" height="90" />}
        </clipPath>
        <clipPath id={`${id}r`}>
          {round ? <rect x="60" y="40" width="66" height="90" />
            : mood === 'sad' ? <path d="M60 62 L120 80 V130 H60Z" /> : <path d="M58 80 L120 73 V130 H58Z" />}
        </clipPath>
      </defs>
      <path d="M22 3H78a10 10 0 0 1 7 3L120 41a10 10 0 0 1 3 7v79a20 20 0 0 1-20 20H22A20 20 0 0 1 2 127V23A20 20 0 0 1 22 3Z" fill={`url(#${id}b)`} />
      <path d="M22 3H78a10 10 0 0 1 7 3L120 41a10 10 0 0 1 3 7v79a20 20 0 0 1-20 20H22A20 20 0 0 1 2 127V23A20 20 0 0 1 22 3Z" fill={`url(#${id}g)`} />
      <path d="M82 5.500a10 10 0 0 1 3 .8L120 41a10 10 0 0 1 1.200 3.200H97a15 15 0 0 1-15-15Z" fill={`url(#${id}f)`} />
      {mood === 'happy' ? (
        <g fill="none" stroke="#fff" strokeWidth="9" strokeLinecap="round">
          <path d="M27 91q13-19 26 0" /><path d="M73 91q13-19 26 0" />
        </g>
      ) : (
        <g className="mascot-eyes">
          <rect x="44" y="82" width="38" height="13" rx="5" fill="#fff" />
          <g clipPath={`url(#${id}l)`}>
            <circle cx="42" cy="86" r="20" fill="#fff" />
            <circle className="mascot-pupil" cx="42" cy="86" r="11.500" fill="#07131f" />
          </g>
          <g clipPath={`url(#${id}r)`}>
            <circle cx="86" cy="86" r="20" fill="#fff" />
            <circle className="mascot-pupil" cx="86" cy="86" r="11.500" fill="#07131f" />
          </g>
        </g>
      )}
    </svg>
  )
}

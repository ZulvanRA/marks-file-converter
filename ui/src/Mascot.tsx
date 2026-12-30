import { useEffect, useId, useRef } from 'react'

export type Tone = 'blue' | 'red' | 'green' | 'purple' | 'orange' | 'navy' | 'yellow' | 'teal' | 'gray'
/** Body from top to bottom, then the folded corner. */
const TONES: Record<Tone, [string, string, string, string, string]> = {
  blue: ['#0c9bf8', '#4fb6fc', '#b9e2ff', '#f2faff', '#a8dbff'],
  red: ['#e92c2c', '#f7645e', '#ffc6c0', '#fff4f2', '#ffb1a9'],
  green: ['#0a9a53', '#3dc07e', '#b6edcf', '#f0fdf6', '#9ce2bd'],
  purple: ['#7736ee', '#a072fb', '#ddcaff', '#f8f3ff', '#c7abff'],
  orange: ['#ec5c12', '#fa8a46', '#ffd7ba', '#fff6ef', '#ffbd90'],
  navy: ['#1c4fcb', '#4c7eef', '#bed1ff', '#f0f5ff', '#a1bcff'],
  yellow: ['#f2a100', '#ffc02e', '#ffe9a6', '#fffbea', '#ffd976'],
  teal: ['#0a8f9c', '#2fbcc6', '#b0ebee', '#effcfd', '#90dce1'],
  gray: ['#6a717d', '#99a0aa', '#dee1e5', '#f7f8f9', '#c2c7cd'],
}
export type Mood = 'idle' | 'wide' | 'working' | 'happy' | 'sad'

/** The Marks mascot: a sheet of paper that looks around. */
export function Mascot({ mood = 'idle', size = 96, follow = false, tone = 'blue', className = '' }: {
  tone?: Tone; mood?: Mood; size?: number; follow?: boolean; className?: string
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

  const color = (i: number) => ({ stopColor: TONES[tone][i] })
  const round = mood === 'wide' || mood === 'working'
  return (
    <svg ref={root} className={`mascot mascot-${mood} ${className}`} width={size * 0.84} height={size}
      viewBox="0 0 126 150" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id={`${id}b`} x1="0" y1="0" x2="0.75" y2="1">
          <stop offset="0" style={color(0)} />
          <stop offset="0.45" style={color(1)} />
          <stop offset="1" style={color(2)} />
        </linearGradient>
        <radialGradient id={`${id}g`} cx="0.5" cy="0.62" r="0.62">
          <stop offset="0" stopColor="#fff" stopOpacity="0" />
          <stop offset="0.72" stopColor="#fff" stopOpacity="0" />
          <stop offset="1" stopColor="#fff" stopOpacity="0.5" />
        </radialGradient>
        <linearGradient id={`${id}f`} x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" style={color(3)} />
          <stop offset="1" style={color(4)} />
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

export function toneOf(type: string): Tone {
  if (type === 'pdf') return 'red'
  if (type === 'scan') return 'yellow'      // Image to text, like a highlighter
  if (type === 'compress') return 'teal'
  if (/^(xls|csv|tsv|ods|excel)/.test(type)) return 'green'
  if (/^(png|jpe?g|webp|bmp|tiff?|images)$/.test(type)) return 'purple'
  if (/^(ppt|odp)/.test(type)) return 'orange'
  if (/^(doc|rtf|odt)/.test(type)) return 'navy'
  return /^(md|markdown)$/.test(type) ? 'blue' : 'gray'
}

/** The mascot as a small file icon, in the colour of the file type. */
export const TypeIcon = ({ type, size = 26 }: { type: string; size?: number }) =>
  <Mascot tone={toneOf(type)} size={size} className="mascot-still" />

/** The name of the app, drawn once in Satoshi ExtraBold, so that the app needs no Satoshi font file. */
export const Wordmark = () => (
  <svg width="48" height="14" viewBox="0.5 -13.200 48 14" fill="currentColor" role="img" aria-label="Marks">
    <path d="M3.73 0H1.34V-12.5H3.73L7.61 -2.86L11.49 -12.5H13.91V0H11.52V-3.23Q11.52 -4.21 11.52 -4.86Q11.52 -5.51 11.54 -5.95Q11.56 -6.4 11.58 -6.73Q11.6 -7.06 11.65 -7.41L8.74 0H6.48L3.58 -7.41Q3.68 -6.77 3.71 -5.93Q3.73 -5.09 3.73 -3.98ZM18.47 0.22Q17.13 0.22 16.35 -0.51Q15.57 -1.24 15.57 -2.45Q15.57 -3.61 16.38 -4.31Q17.19 -5 18.7 -5.12L21.15 -5.31V-5.47Q21.15 -5.97 20.95 -6.29Q20.76 -6.61 20.41 -6.76Q20.06 -6.91 19.56 -6.91Q18.68 -6.91 18.22 -6.58Q17.75 -6.24 17.75 -5.62H15.79Q15.79 -6.56 16.27 -7.25Q16.75 -7.95 17.63 -8.33Q18.51 -8.71 19.68 -8.71Q20.87 -8.71 21.7 -8.29Q22.54 -7.87 22.99 -7.05Q23.43 -6.23 23.43 -5.03V0H21.37L21.2 -1.18Q20.97 -0.57 20.2 -0.17Q19.44 0.22 18.47 0.22ZM19.27 -1.53Q20.12 -1.53 20.64 -1.99Q21.16 -2.44 21.16 -3.29V-3.74L19.62 -3.61Q18.72 -3.54 18.34 -3.27Q17.96 -3.01 17.96 -2.55Q17.96 -2.04 18.29 -1.78Q18.62 -1.53 19.27 -1.53ZM30.61 -8.47V-6.27H29.81Q28.68 -6.27 28.04 -5.7Q27.4 -5.12 27.4 -3.88V0H25.05V-8.43H27.26L27.44 -6.65H27.23Q27.4 -7.5 28.01 -8.04Q28.63 -8.58 29.65 -8.58Q29.88 -8.58 30.11 -8.56Q30.35 -8.53 30.61 -8.47ZM33.98 0H31.64V-12.74H33.98V-5.16L36.99 -8.45H39.93L36.74 -5.1L39.85 0H37.14L35.1 -3.36L33.98 -2.19ZM40.05 -2.61H42.27Q42.3 -2.12 42.66 -1.84Q43.01 -1.55 43.66 -1.55Q44.34 -1.55 44.67 -1.79Q45.01 -2.03 45.01 -2.41Q45.01 -2.66 44.83 -2.87Q44.66 -3.08 44.14 -3.2L42.6 -3.54Q41.45 -3.8 40.88 -4.37Q40.31 -4.94 40.31 -6Q40.31 -6.86 40.76 -7.46Q41.21 -8.06 41.99 -8.39Q42.76 -8.71 43.76 -8.71Q44.72 -8.71 45.46 -8.36Q46.19 -8.02 46.6 -7.39Q47.02 -6.76 47.02 -5.91H44.8Q44.79 -6.41 44.49 -6.7Q44.2 -6.99 43.65 -6.99Q43.13 -6.99 42.83 -6.74Q42.53 -6.5 42.53 -6.1Q42.53 -5.48 43.53 -5.25L45.07 -4.91Q46.13 -4.68 46.67 -4.15Q47.22 -3.61 47.22 -2.62Q47.22 -1.75 46.76 -1.1Q46.3 -0.46 45.47 -0.12Q44.65 0.22 43.58 0.22Q41.95 0.22 41 -0.57Q40.05 -1.35 40.05 -2.61Z" />
  </svg>
)

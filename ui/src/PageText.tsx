import { useEffect, useRef, useState } from 'react'
import { get, type PageLine } from './api'

const FONT = 'Arial, sans-serif'
let pen: CanvasRenderingContext2D | null = null
/** How wide a text is at a font size of 100. */
function wide(text: string) {
  pen ??= document.createElement('canvas').getContext('2d')!
  pen.font = `100px ${FONT}`
  return pen.measureText(text).width || 1
}

/** The words of a page, unseen above its picture, so that they can be selected and copied. */
export function PageText({ id, page, ratio }: { id: string; page: number; ratio: number }) {
  const box = useRef<HTMLDivElement>(null)
  const [lines, setLines] = useState<PageLine[]>([])
  useEffect(() => {
    let live = true
    const watch = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return
      watch.disconnect()
      get<{ lines: PageLine[] }>('/api/page-text', { key: id, n: String(page) }).then((d) => live && setLines(d.lines)).catch(() => {})
    }, { rootMargin: '600px' })
    watch.observe(box.current!)
    return () => { live = false; watch.disconnect() }
  }, [id, page])
  return (
    <div className="page-text" ref={box} style={{ fontFamily: FONT }}>
      {lines.map(([left, top, width, height, text], i) => {
        const size = height * ratio * 85                    // in hundredths of the width of the page
        return <div key={i} style={{ left: `${left * 100}%`, top: `${top * 100}%`, fontSize: `${size}cqw`, lineHeight: `${height * ratio * 100}cqw`,
          transform: `scaleX(${(width * 1e4) / (wide(text) * size)})` }}>{text}</div>
      })}
    </div>
  )
}

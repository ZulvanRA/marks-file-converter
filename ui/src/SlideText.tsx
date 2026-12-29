import { useLayoutEffect, useRef, type CSSProperties } from 'react'

const SPEED = 45            // pixels a second: slow enough to read along
const FADE = 20             // the soft edge in app.css

/** One line of text. If it does not fit, it slides to its end while the button around it is hovered or focused. */
export function SlideText({ text }: { text: string }) {
  const box = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    const el = box.current!
    const measure = () => {
      const over = (el.firstElementChild as HTMLElement).offsetWidth - el.clientWidth
      const far = over > 0 ? over + FADE : 0
      el.toggleAttribute('data-long', far > 0)
      el.style.setProperty('--far', `${-far}px`)
      el.style.setProperty('--time', `${Math.round((far / SPEED) * 1000)}ms`)
      // Without the movement, a tooltip shows the rest.
      el.title = far && matchMedia('(prefers-reduced-motion: reduce)').matches ? text : ''
    }
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    void document.fonts.ready.then(measure)
    return () => watch.disconnect()
  }, [text])
  return <span className="slide" ref={box} style={{ '--fade': `${FADE}px` } as CSSProperties}><span>{text}</span></span>
}

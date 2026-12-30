import { useEffect, useRef, useState, type ReactNode } from 'react'

const BLOCK = 40
const GAP = 16                                              // below every page, as in app.css

type BlockProps = { from: number; sizes: [number, number][]; keep: boolean; page: (index: number) => ReactNode }

/** Some pages in a row. Far from what the user sees they are only an empty space of the same height. */
function Block({ from, sizes, keep, page }: BlockProps) {
  const box = useRef<HTMLDivElement>(null)
  const [near, setNear] = useState(from === 0)
  useEffect(() => {
    const watch = new IntersectionObserver((seen) => setNear(seen[seen.length - 1].isIntersecting),
      { root: box.current!.closest('.original'), rootMargin: '2000px 0px' })
    watch.observe(box.current!)
    return () => watch.disconnect()
  }, [])
  const height = sizes.reduce((sum, [w, h]) => sum + h / w, 0)
  return (
    <div ref={box} className="page-block" data-page={from + 1} data-pages={sizes.length}>
      {near || keep ? sizes.map((_, i) => page(from + i)) : <div style={{ paddingBottom: `calc(${height * 100}% + ${sizes.length * GAP}px)` }} />}
    </div>
  )
}

/** The pages of a document. A long one is built in parts, so that it opens as fast as a short one.
    `keep` is a page that must exist even if it is far away. */
export function PageList({ sizes, keep, page }: { sizes: [number, number][]; keep?: number; page: (index: number) => ReactNode }) {
  if (sizes.length <= BLOCK) return <>{sizes.map((_, i) => page(i))}</>
  return <>{Array.from({ length: Math.ceil(sizes.length / BLOCK) }, (_, n) => {
    const from = n * BLOCK
    return <Block key={n} from={from} sizes={sizes.slice(from, from + BLOCK)} page={page} keep={keep !== undefined && keep > from && keep <= from + BLOCK} />
  })}</>
}

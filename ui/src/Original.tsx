import { useEffect, useState, type RefObject } from 'react'
import { ExternalLink } from 'lucide-react'
import { Button } from '@/components/ui/button-clean'
import { Skeleton } from '@/components/ui/skeleton-clean'
import { errorText, get, post, type Mark, type OriginalPages } from './api'
import { Mascot } from './Mascot'
import { useToast } from './Toasts'

/** The Original beside its Markdown: real pages for PDF and pictures, a way to open it for the rest. */
export function Original({ mark, pane }: { mark: Mark; pane: RefObject<HTMLDivElement | null> }) {
  const [data, setData] = useState<OriginalPages | null>(null)
  const toast = useToast()
  useEffect(() => {
    let live = true
    setData(null)
    if (!mark.original) return
    get<OriginalPages>('/api/original', { id: mark.id })
      .then((d) => live && setData(d))
      .catch(() => live && setData({ name: '', pages: [] }))
    return () => { live = false }
  }, [mark.id, mark.original])

  const open = () => post('/api/open', { what: 'original', id: mark.id }).catch((e) => toast(errorText(e), 'danger'))

  if (!mark.original)
    return <div className="original-none"><Mascot size={84} /><p>This document was not converted by Marks, so there is no original to compare.</p></div>
  if (data && !data.pages.length)
    return (
      <div className="original-none">
        <Mascot size={84} />
        <p>Marks cannot show {mark.type.toUpperCase()} files here yet. Open the original in its own app to compare.</p>
        <Button variant="secondary" icon={<ExternalLink size={15} />} onClick={open}>Open original</Button>
      </div>
    )
  return (
    <div className="original" ref={pane} tabIndex={0} role="region" aria-label="Original document">
      {!data && <Skeleton className="original-wait" />}
      {data?.pages.map(([w, h], i) => (
        <figure key={i} data-page={i + 1}>
          <img loading="lazy" style={{ aspectRatio: `${w} / ${h}` }} alt={`Page ${i + 1} of the original`}
            src={`/original/page?${new URLSearchParams({ id: mark.id, n: String(i + 1), w: '1300' })}`} />
          {data.pages.length > 1 && <figcaption>{i + 1}</figcaption>}
        </figure>
      ))}
    </div>
  )
}

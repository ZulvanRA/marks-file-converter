import { useState } from 'react'
import { Loading, Skeleton } from '@/components/ui/skeleton-clean'

/* Grey shapes in the place of what is coming, so that a slow computer shows where things will be. */

const LINES = ['96%', '100%', '91%', '97%', '62%']
const Text = ({ lines = LINES }: { lines?: string[] }) => <div className="wait-text">{lines.map((w, i) => <Skeleton key={i} width={w} height={11} />)}</div>

export const WaitingRows = ({ count = 7 }: { count?: number }) => (
  <div className="wait-rows">{Array.from({ length: count }, (_, i) => (
    <div key={i}><Skeleton width={22} height={26} /><Skeleton width={`${[34, 22, 41, 28, 37, 19, 31][i % 7]}%`} height={12} /><Skeleton width={64} height={10} /></div>))}</div>
)

export const WaitingList = () => (
  <Loading label="Opening the folder" className="page"><div><Skeleton width={220} height={26} /><div className="wait-under"><Skeleton width={110} height={11} /></div><WaitingRows /></div></Loading>
)

export const WaitingText = () => (
  <div className="article wait-article"><div><Skeleton width="58%" height={28} /><Text /><Skeleton width="34%" height={19} /><Text lines={['93%', '100%', '71%']} /><Skeleton height={120} radius={10} /><Text /></div></div>
)

export const WaitingReader = () => (
  <Loading label="Opening the document" className="reader">
    <div className="reader-head"><div className="wait-title"><Skeleton width={70} height={9} /><Skeleton width={210} height={14} /></div><Skeleton width={210} height={30} radius={8} /><Skeleton width={190} height={30} radius={8} /></div>
    <div className="reader-body"><WaitingText /></div>
  </Loading>
)

/** A sheet of paper. `note` says why it takes longer. */
export const WaitingPage = ({ note }: { note?: string }) => (
  <Loading label="Opening the document" className="original">
    <div className="wait-page"><Skeleton width="52%" height={24} /><Text /><Text lines={['98%', '94%', '100%', '45%']} /><Skeleton height={150} radius={8} /><Text /></div>
    {note && <p className="wait-note">{note}</p>}
  </Loading>
)

/** One page or picture, grey until it is drawn. */
export function PageImage({ size, ...rest }: { size?: [number, number]; src: string; alt: string }) {
  const [ready, setReady] = useState('')
  return (
    <span className="page-image" style={size && { aspectRatio: `${size[0]} / ${size[1]}` }}>
      {ready === '' && size && <Skeleton height="100%" radius={0} />}
      <img {...rest} loading="lazy" onLoad={() => setReady(rest.src)} onError={() => setReady(rest.src)} />
    </span>
  )
}

/** The whole window, before Marks knows what is in the Library. */
export const WaitingApp = ({ wide }: { wide: boolean }) => (
  <Loading label="Starting Marks" className="app" data-wide={wide || undefined}>
    <div className="sidebar" data-wide={wide || undefined}><div className="brand"><Skeleton width={26} height={30} />{wide && <Skeleton width={70} height={14} />}</div>
      <Skeleton width={wide ? '100%' : 28} height={wide ? 34 : 28} radius={8} />{[62, 48, 74, 58, 80].map((w) => <div className="wait-link" key={w}><Skeleton width={16} height={16} />{wide && <Skeleton width={w} height={11} />}</div>)}</div>
    <main><div className="page"><div><Skeleton width={340} height={38} radius={10} /><div className="wait-hero"><Skeleton height={250} radius={14} /></div><Skeleton width={80} height={15} /><WaitingRows count={5} /></div></div></main>
  </Loading>
)

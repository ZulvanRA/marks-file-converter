/** Every place in `root` where `query` occurs, also across bold or linked words.
    With `loose`, every place of its single words if the whole does not occur. */
export function findRanges(root: HTMLElement, query: string, loose = false): Range[] {
  const want = query.replace(/\s+/g, ' ').trim().toLowerCase()
  if (!want) return []
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  const nodes: { node: Text; start: number }[] = []
  let all = '', block: Element | null = null
  while (walker.nextNode()) {
    const node = walker.currentNode as Text
    const parent = node.parentElement?.closest('p,li,td,th,h1,h2,h3,h4,h5,h6,pre,blockquote,.md-part') ?? null
    if (parent !== block && all) all += '\n'
    block = parent
    nodes.push({ node, start: all.length })
    // One letter stays one letter, so that positions keep matching the page.
    all += node.data.replace(/\s/g, ' ').replace(/[A-Z\u00c0-\u00de]/g, (c) => c.toLowerCase())
  }
  const at = (pos: number, end: boolean) => {
    let lo = 0, hi = nodes.length - 1
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1
      if (nodes[mid].start < pos + (end ? 0 : 1)) lo = mid
      else hi = mid - 1
    }
    return [nodes[lo].node, Math.min(pos - nodes[lo].start, nodes[lo].node.length)] as const
  }
  const out: Range[] = []
  const places = (word: string) => {
    const found: [number, number][] = []
    for (let i = all.indexOf(word); i >= 0 && found.length < 2000; i = all.indexOf(word, i + word.length)) found.push([i, i + word.length])
    return found
  }
  let found = places(want)
  if (!found.length && loose) found = [...new Set(want.split(' '))].flatMap(places).sort((a, b) => a[0] - b[0])
  for (const [from, to] of found) {
    const range = document.createRange()
    range.setStart(...at(from, false))
    range.setEnd(...at(to, true))
    out.push(range)
  }
  return out
}

export type MarkSummary = {
  id: string; name: string; folder: string; modified: number; created: number | null
  favorite: boolean; type: string; hits?: number; snippet?: string
}
export type Mark = MarkSummary & {
  text: string; version: string; notes: string[]; corrected: boolean
  original: string | null; originalName: string | null
}
export type Conversion = {
  id: string; name: string; size: number; folder: string; message: string; mark: string | null; target: Target
  /** How many files go into this PDF, or 0. */
  parts: number
  status: 'queued' | 'converting' | 'done' | 'duplicate' | 'failed' | 'stopped'
}
export type Target = 'markdown' | 'pdf' | 'word' | 'excel' | 'images'
export type Theme = 'system' | 'light' | 'dark'
export type TextSize = 'small' | 'medium' | 'large'
export type AppState = {
  folders: string[]; marks: MarkSummary[]; recent: string[]; conversions: Conversion[]
  version: string; native: boolean
  targets: Record<Target, string[]>; views: { root: string; name: string; path: string }[]
  settings: { theme: Theme; textSize: TextSize; library: string; synced: boolean; sidebar: boolean; target: Target; scanFields: 'separate' | 'joined'; window: 'windowed' | 'borderless' }
}
export type Shown =
  | { kind: 'pages'; key: string; pages: [number, number][] }
  | { kind: 'markdown'; text: string; base: string }
  | { kind: 'none'; message?: string }
export type Listing = {
  root: string; name: string; path: string; other: number
  folders: { name: string; path: string }[]
  files: { name: string; path: string; type: string; size: number; modified: number }[]
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let answer: Response
  try {
    answer = await fetch(path, { ...init, headers: { 'X-Marks': '1', ...init?.headers } })
  } catch {
    throw new ApiError('Marks is not responding. Close it and open it again.', 0)
  }
  const data = await answer.json().catch(() => null)
  if (!answer.ok) throw new ApiError(data?.error ?? 'Something went wrong. Try again.', answer.status)
  return data as T
}

export const get = <T,>(path: string, query: Record<string, string> = {}) => {
  const q = new URLSearchParams(query).toString()
  return request<T>(q ? `${path}?${q}` : path)
}

export const post = <T = unknown,>(path: string, body: unknown = {}) =>
  request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export const upload = (file: File, folder: string, target: Target) => {
  const form = new FormData()
  form.append('folder', folder)
  form.append('target', target)
  form.append('file', file, file.name || 'document')
  return request<string>('/api/add', { method: 'POST', body: form })
}

export const combine = (items: { file?: File; root?: string; path?: string }[], name: string, folder: string) => {
  const form = new FormData()
  let files = 0
  form.append('order', JSON.stringify(items.map((i) => (i.file ? files++ : { root: i.root, path: i.path }))))
  form.append('name', name)
  form.append('folder', folder)
  for (const { file } of items) if (file) form.append('file', file, file.name || 'document')
  return request<string>('/api/combine', { method: 'POST', body: form })
}

export type Point = [number, number]
/** What is in a picture. Positions are polygons in the pixels of the picture. */
export type Scanned = {
  key: string; name: string; width: number; height: number; more: boolean
  lines: { text: string; shape: Point[]; words: { start: number; end: number; shape: Point[] }[] }[]
  codes: { text: string; kind: string; shape: Point[] }[]
}
export const scan = ({ file, root, path }: { file?: File; root?: string; path?: string }) => {
  if (!file) return post<Scanned>('/api/scan', { root, path })
  const form = new FormData()
  form.append('file', file, file.name || 'picture.png')
  return request<Scanned>('/api/scan', { method: 'POST', body: form })
}

/** A file in Compress. `pages` has the sizes of the pages of a PDF. */
export type Bulky = { key: string; name: string; size: number; pages: [number, number][] }
export type Level = 'small' | 'balanced' | 'best'
export type Shrunk = { before: number; after: number; smaller: boolean }
export const openCompress = ({ file, root, path }: { file?: File; root?: string; path?: string }) => {
  if (!file) return post<Bulky>('/api/compress', { root, path })
  const form = new FormData()
  form.append('file', file, file.name || 'picture.png')
  return request<Bulky>('/api/compress', { method: 'POST', body: form })
}

export const folderUrl = (path: string) => path.split('/').map(encodeURIComponent).join('/')
export const errorText = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong. Try again.')
export const isActive = (c: Conversion) => c.status === 'queued' || c.status === 'converting'
export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString('en')} ${n === 1 ? one : many}`

export function when(seconds: number) {
  const date = new Date(seconds * 1000)
  const days = Math.floor((new Date().setHours(0, 0, 0, 0) - new Date(date).setHours(0, 0, 0, 0)) / 864e5)
  if (days <= 0) return date.toLocaleTimeString('en', { hour: 'numeric', minute: '2-digit' })
  if (days === 1) return 'Yesterday'
  return date.toLocaleDateString('en', { day: 'numeric', month: 'short', year: days > 300 ? 'numeric' : undefined })
}

/** All files in a drop, including those inside dropped folders. */
export async function droppedFiles(data: DataTransfer): Promise<File[]> {
  // Both must be read before the first await: afterwards the browser empties the drop.
  const items = [...data.items].filter((i) => i.kind === 'file').map((i) => ({ entry: i.webkitGetAsEntry(), file: i.getAsFile() }))
  const out: File[] = []
  const walk = async (entry: FileSystemEntry | null): Promise<void> => {
    if (!entry) return
    if (entry.isFile) {
      out.push(await new Promise<File>((ok, no) => (entry as FileSystemFileEntry).file(ok, no)))
      return
    }
    const reader = (entry as FileSystemDirectoryEntry).createReader()
    for (;;) {
      const some = await new Promise<FileSystemEntry[]>((ok, no) => reader.readEntries(ok, no))
      if (!some.length) return
      for (const child of some) await walk(child)
    }
  }
  for (const { entry, file } of items) {
    if (entry) await walk(entry)
    else if (file) out.push(file)
  }
  return out
}

export const TARGET_NAMES: Record<Target, string> = { markdown: 'Markdown', pdf: 'PDF', word: 'Word', excel: 'Excel', images: 'page images' }

export function fileSize(bytes: number) {
  if (bytes < 1000) return `${bytes} B`
  const [n, unit] = bytes < 1e6 ? [bytes / 1e3, 'KB'] : bytes < 1e9 ? [bytes / 1e6, 'MB'] : [bytes / 1e9, 'GB']
  return `${n < 10 ? n.toFixed(1) : Math.round(n)} ${unit}`
}

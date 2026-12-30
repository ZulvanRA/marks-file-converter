import { createContext, useContext } from 'react'
import { isMark, type AppState, type Mark, type MarkSummary, type Target } from './api'

export type View =
  | { name: 'home' } | { name: 'favorites' } | { name: 'scan' } | { name: 'compress' }
  | { name: 'folder'; folder: string } | { name: 'mark'; id: string; find?: string }
  /** A document that is not Markdown. `root` is empty for the Library. */
  | { name: 'file'; root: string; path: string; find?: string }
  /** A folder of the computer that the user looks into. */
  | { name: 'outside'; root: string; path: string }

export type Ask =
  | { kind: 'rename'; mark: MarkSummary } | { kind: 'move'; mark: MarkSummary } | { kind: 'delete'; mark: MarkSummary }
  | { kind: 'again'; mark: Mark } | { kind: 'versions'; mark: Mark } | { kind: 'move-folder'; folder: string }
  | { kind: 'rename-folder'; folder: string } | { kind: 'delete-folder'; folder: string }
  | { kind: 'settings' }
  | { kind: 'licenses' }

export type Actions = {
  state: AppState
  view: View
  go: (view: View) => void
  ask: (ask: Ask) => void
  refresh: () => Promise<void>
  add: (files: File[]) => void
  pick: () => void
  search: () => void
  viewFolder: () => void
  /** Opens a picture that Marks can already see in Image to text. */
  readPicture: (root: string, path: string) => void
  /** Opens a file that Marks can already see in Compress. */
  compress: (root: string, path: string) => void
  convert: (root: string, path: string, target: Target) => void
  set: (values: Partial<AppState['settings']>) => void
  favorite: (mark: MarkSummary) => void
  /** The reader asks here before unsaved text is lost. */
  guard: { current: ((go: () => void) => boolean) | null }
}

export const ActionsContext = createContext<Actions>(null!)
export const useActions = () => useContext(ActionsContext)
export const folderName = (path: string) => path.split('/').pop() || 'Library'

/** Image to text or Compress: they stay on Home and add nothing by themselves. */
export const toolOf = (view: View) => (view.name === 'scan' || view.name === 'compress' ? view.name : null)

/** Where something in the Library opens: a folder, a Mark, or another document. */
export const viewOf = (id: string, find?: string): View =>
  id.startsWith('folder:') ? { name: 'folder', folder: id.slice(7) }
    : isMark(id) ? { name: 'mark', id, find } : { name: 'file', root: '', path: id, find }

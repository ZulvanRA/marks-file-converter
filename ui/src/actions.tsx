import { createContext, useContext } from 'react'
import type { AppState, Mark, MarkSummary } from './api'

export type View =
  | { name: 'home' } | { name: 'favorites' } | { name: 'review' }
  | { name: 'folder'; folder: string } | { name: 'mark'; id: string; find?: string }

export type Ask =
  | { kind: 'rename'; mark: MarkSummary } | { kind: 'move'; mark: MarkSummary } | { kind: 'delete'; mark: MarkSummary }
  | { kind: 'again'; mark: Mark }
  | { kind: 'new-folder'; parent: string } | { kind: 'rename-folder'; folder: string } | { kind: 'delete-folder'; folder: string }
  | { kind: 'settings' }

export type Actions = {
  state: AppState
  view: View
  go: (view: View) => void
  ask: (ask: Ask) => void
  refresh: () => Promise<void>
  add: (files: File[]) => void
  pick: () => void
  search: () => void
  favorite: (mark: MarkSummary) => void
  /** The reader asks here before unsaved text is lost. */
  guard: { current: ((go: () => void) => boolean) | null }
}

export const ActionsContext = createContext<Actions>(null!)
export const useActions = () => useContext(ActionsContext)
export const folderName = (path: string) => path.split('/').pop() || 'Library'

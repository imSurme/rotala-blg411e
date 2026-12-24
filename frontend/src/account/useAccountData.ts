import { useCallback, useEffect, useState } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'

export type Loaded<T> =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready'; data: T }

export type LoadResult<T> =
  | { ok: true; data: T }
  | { ok: false; message?: string; loginNeeded?: boolean }

/**
 * What a section of the account page asks the API for. Each section loads alone, so one that fails
 * leaves the others, "Log out" and the deletion working. `load` must keep its identity between
 * renders. An answer that comes after the page was left, or after a newer request, is dropped.
 */
export function useAccountData<T>(load: () => Promise<LoadResult<T>>) {
  const [state, setState] = useState<Loaded<T>>({ status: 'loading' })
  const [generation, setGeneration] = useState(0)

  useEffect(() => {
    let current = true
    load().then((result) => {
      if (!current) return
      if (result.ok) setState({ status: 'ready', data: result.data })
      // An ended session takes the app to the login page.
      else if (!result.loginNeeded)
        setState({ status: 'failed', message: result.message ?? SOMETHING_WENT_WRONG })
    })
    return () => {
      current = false
    }
  }, [load, generation])

  const reload = useCallback(() => {
    setState({ status: 'loading' })
    setGeneration((value) => value + 1)
  }, [])
  /** Changes the loaded data after the API accepted a change, without asking for it again. */
  const change = useCallback(
    (next: (data: T) => T) =>
      setState((now) =>
        now.status === 'ready' ? { status: 'ready', data: next(now.data) } : now,
      ),
    [],
  )
  return { state, reload, change }
}

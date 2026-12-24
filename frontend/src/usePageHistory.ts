import { useEffect, useLayoutEffect, useRef } from 'react'

/** The page a history entry stands for, and the account it belongs to. */
interface Entry<View extends string> {
  owner: string
  view: View
  openId: string | null
}

/** Rotala's entry in a history state, or undefined for another one, also for one that another
 * version of the site wrote with a page this one does not have. */
function entryOf<View extends string>(state: unknown, views: readonly View[]) {
  const entry = (state as { rotala?: Entry<View> } | null)?.rotala
  const known =
    entry &&
    views.includes(entry.view) &&
    (entry.openId === null || typeof entry.openId === 'string')
  return known ? entry : undefined
}

/**
 * Gives every page an entry in the browser's history, so Back and Forward, and the back gesture of
 * a phone, move between Rotala's pages instead of leaving the site (NFR-17). The address stays the
 * same. An entry carries only the ids of its account and route, and opens only for that account: a
 * traveler who goes back to a page of another one stays on the open page (NFR-15).
 */
export function usePageHistory<View extends string>({
  views,
  owner,
  view,
  openId,
  onMove,
}: {
  /** Every page there is; the same list each time. */
  views: readonly View[]
  /** The account that uses the page; nothing is recorded while nobody is logged in. */
  owner: string | null
  view: View
  /** The route open in the route view. */
  openId: string | null
  /** Shows the page the traveler went back or forward to. */
  onMove: (view: View, openId: string | null) => void
}) {
  // The entry of the open page. Not read from `history.state`: when the traveler presses Back twice
  // quickly, the browser is already one page further than the page that is being shown.
  const at = useRef<Entry<View>>(undefined)

  // Before the browser can handle the next Back: a late record of a page left already would count as
  // a new page and drop the later ones.
  useLayoutEffect(() => {
    if (!owner) {
      // Back still moves the browser on the login page, so the entry there is not known any more.
      at.current = undefined
      return
    }
    // Every page opens at its top (App); the browser would scroll it to where another one was.
    history.scrollRestoration = 'manual'
    const { current } = at
    if (current?.owner === owner && current.view === view && current.openId === openId) return
    at.current = { owner, view, openId }
    const state = { rotala: at.current }
    // The first page after a login or a reload takes the place of the entry that is there.
    if (current?.owner === owner) history.pushState(state, '')
    else history.replaceState(state, '')
  }, [owner, view, openId])

  useEffect(() => {
    if (!owner) return
    function onPopState(event: PopStateEvent) {
      const entry = entryOf(event.state, views)
      if (entry?.owner === owner) {
        at.current = entry
        onMove(entry.view, entry.openId)
      } else history.replaceState({ rotala: at.current }, '')
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [views, owner, onMove])
}

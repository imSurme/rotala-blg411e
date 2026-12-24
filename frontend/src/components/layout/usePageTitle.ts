import { useEffect } from 'react'

/**
 * Names the open page in the browser's tab, bookmarks and history: "My routes · Rotala" (WCAG
 * 2.4.2). The address does not change between the pages, so the title is the only name they have
 * there. Nothing while `page` is undefined, for a page that is kept but not shown.
 */
export function usePageTitle(page: string | undefined) {
  useEffect(() => {
    if (page) document.title = `${page} · Rotala`
  }, [page])
}

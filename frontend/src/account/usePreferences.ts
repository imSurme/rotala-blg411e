import { useCallback, useEffect, useState } from 'react'

import { getPreferences, type Preferences } from '@/api/accountData'

/**
 * The saved preferences of `userId` for the trip form, and the way to replace them after a save.
 * They belong to one account and are never given to another (NFR-15). A failure stays silent: the
 * form then starts empty, as without preferences. Implements FR-77.
 */
export function usePreferences(
  userId: string | null,
): [Preferences | undefined, (preferences: Preferences) => void] {
  const [stored, setStored] = useState<{ owner: string; preferences: Preferences }>()

  useEffect(() => {
    if (!userId) return
    let current = true
    void getPreferences().then((result) => {
      if (current && result.ok) setStored({ owner: userId, preferences: result.data })
    })
    return () => {
      current = false
    }
  }, [userId])

  const replace = useCallback(
    (preferences: Preferences) => {
      if (userId) setStored({ owner: userId, preferences })
    },
    [userId],
  )
  return [stored?.owner === userId ? stored?.preferences : undefined, replace]
}

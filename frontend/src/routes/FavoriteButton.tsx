import { HeartIcon } from '@phosphor-icons/react'
import { useState } from 'react'

import { useAccountData } from '@/account/useAccountData'
import { addFavorite, getFavorites, removeFavorite } from '@/api/accountData'
import { messageText, useTexts } from '@/i18n'

/**
 * The heart of a visited place. It shows only what the API knows: nothing until the favorites are
 * loaded, and a click counts after the answer. A place that is no longer active can only be taken
 * out. Implements FR-78 (#173).
 */
export function FavoriteButton({ placeId, isActive }: { placeId: number; isActive: boolean }) {
  const t = useTexts()
  const { state, change } = useAccountData(getFavorites)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string>()

  if (state.status !== 'ready') return null
  const marked = state.data.favorites.some((favorite) => favorite.place_id === placeId)
  if (!marked && !isActive) return null

  async function toggle() {
    if (busy) return
    setBusy(true)
    setProblem(undefined)
    const result = await (marked ? removeFavorite(placeId) : addFavorite(placeId))
    setBusy(false)
    if (result.ok) change(() => result.data)
    else setProblem(result.message)
  }

  return (
    <div>
      <button type="button" className="favorite-toggle" aria-busy={busy} onClick={toggle}>
        <HeartIcon size={20} weight={marked ? 'fill' : 'regular'} aria-hidden="true" />
        {marked ? t.account.favorites.remove : t.account.favorites.add}
      </button>
      {problem && (
        <p role="alert" className="form-error">
          {messageText(problem)}
        </p>
      )}
    </div>
  )
}

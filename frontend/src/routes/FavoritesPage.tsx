import { HeartIcon, TrashIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useState } from 'react'

import { listFavorites, removeFavorite, type FavoritePlace } from '@/api/community'
import { messageText, placeName, useTexts } from '@/i18n'

type LoadState =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready'; items: FavoritePlace[] }

export function FavoritesPage() {
  const t = useTexts()
  const [state, setState] = useState<LoadState>({ status: 'loading' })
  const [removingId, setRemovingId] = useState<number | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setState({ status: 'loading' })
    setActionError(null)
    const res = await listFavorites()
    if (res.ok) setState({ status: 'ready', items: res.data.favorites })
    else if (!res.loginNeeded) setState({ status: 'failed', message: res.message })
  }, [])

  useEffect(() => {
    let active = true
    ;(async () => {
      if (!active) return
      await load()
    })()
    return () => {
      active = false
    }
  }, [load])

  async function handleRemove(placeId: number) {
    if (removingId !== null) return
    setRemovingId(placeId)
    setActionError(null)
    const res = await removeFavorite(placeId)
    setRemovingId(null)
    if (!res.ok) {
      setActionError(res.message)
      return
    }
    setState((prev) =>
      prev.status === 'ready'
        ? { status: 'ready', items: prev.items.filter((item) => item.place_id !== placeId) }
        : prev,
    )
  }

  return (
    <main className="page favorites-page">
      <div className="favorites-header">
        <div>
          <h1>{t.favorites.heading}</h1>
          <p className="hint">{t.favorites.subtitle}</p>
        </div>
        {state.status === 'ready' && state.items.length > 0 && (
          <span className="hint">{t.favorites.count(state.items.length)}</span>
        )}
      </div>

      {actionError && (
        <p role="alert" className="form-error">
          {messageText(actionError)}
        </p>
      )}

      {state.status === 'loading' && (
        <p role="status" className="hint">
          {t.favorites.loading}
        </p>
      )}
      {state.status === 'failed' && (
        <div role="alert" className="form-error routes-problem">
          <span>{messageText(state.message)}</span>
          <button type="button" className="inline-link" onClick={load}>
            {t.common.tryAgain}
          </button>
        </div>
      )}
      {state.status === 'ready' && state.items.length === 0 && (
        <p className="hint favorites-empty">{t.favorites.empty}</p>
      )}
      {state.status === 'ready' && state.items.length > 0 && (
        <ul className="favorites-list">
          {state.items.map((item) => {
            const category =
              t.categories[item.category_code as keyof typeof t.categories] ?? item.category_code
            return (
              <li key={item.place_id} className="favorite-card">
                <div className="favorite-card-info">
                  <div className="favorite-card-title">
                    <HeartIcon size={17} weight="fill" aria-hidden="true" className="heart-filled" />
                    <strong>{placeName(item)}</strong>
                    <span className="hint">· {category}</span>
                  </div>
                  {item.description && <p className="hint">{item.description}</p>}
                </div>
                <button
                  type="button"
                  className="inline-link danger-link"
                  disabled={removingId === item.place_id}
                  onClick={() => handleRemove(item.place_id)}
                >
                  <TrashIcon size={15} aria-hidden="true" />
                  {t.favorites.remove}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </main>
  )
}

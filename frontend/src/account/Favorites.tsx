import { useState } from 'react'

import { getFavorites, removeFavorite, type Favorite } from '@/api/accountData'
import { messageText, placeName, useTexts } from '@/i18n'
import { MAX_TRIP_PLACES, type TripPlace } from '@/trip/types'

import { AccountSection, WhenLoaded } from './AccountSection'
import { focusSection } from './focusSection'
import { useAccountData } from './useAccountData'

interface FavoritesProps {
  /** The places already in the new trip. */
  chosen: TripPlace[]
  onChoose: (places: TripPlace[]) => void
  onPlanTrip: () => void
}

/** The favorite places, each put into the new trip with one click. Implements FR-78 (#173). */
export function Favorites({ chosen, onChoose, onPlanTrip }: FavoritesProps) {
  const t = useTexts()
  const texts = t.account.favorites
  const { state, reload, change } = useAccountData(getFavorites)
  const [busy, setBusy] = useState<number>()
  const [problem, setProblem] = useState<string>()

  const without = (placeId: number) => chosen.filter((place) => place.place_id !== placeId)

  async function remove({ place_id }: Favorite) {
    if (busy !== undefined) return
    setBusy(place_id)
    setProblem(undefined)
    const result = await removeFavorite(place_id)
    setBusy(undefined)
    if (!result.ok) return setProblem(result.message)
    change(() => result.data)
    focusSection('favorites')
  }

  return (
    <AccountSection id="favorites" title={texts.title} hint={texts.hint}>
      <WhenLoaded state={state} reload={reload}>
        {({ favorites }) =>
          favorites.length === 0 ? (
            <p className="hint">{texts.none}</p>
          ) : (
            <ul className="account-list">
              {favorites.map((favorite) => {
                const { place_id, name, name_en } = favorite
                const shown = placeName(favorite)
                const inTrip = chosen.some((place) => place.place_id === place_id)
                return (
                  <li key={place_id} className="favorite-row">
                    <div>
                      <h3>{shown}</h3>
                      <p className="hint">
                        {favorite.is_active
                          ? t.route.categories[favorite.category_code]
                          : texts.inactive}
                        {inTrip && ` · ${texts.inTrip}`}
                      </p>
                    </div>
                    <div className="account-actions">
                      {favorite.is_active && (
                        <button
                          type="button"
                          className="inline-link"
                          aria-label={
                            inTrip ? texts.removeFromTripOf(shown) : texts.addToTripOf(shown)
                          }
                          disabled={!inTrip && chosen.length >= MAX_TRIP_PLACES}
                          onClick={() =>
                            onChoose(
                              inTrip ? without(place_id) : [...chosen, { place_id, name, name_en }],
                            )
                          }
                        >
                          {inTrip ? texts.removeFromTrip : texts.addToTrip}
                        </button>
                      )}
                      <button
                        type="button"
                        className="inline-link"
                        aria-label={texts.removeOf(shown)}
                        disabled={busy === place_id}
                        onClick={() => remove(favorite)}
                      >
                        {texts.remove}
                      </button>
                    </div>
                  </li>
                )
              })}
            </ul>
          )
        }
      </WhenLoaded>
      {problem && (
        <p role="alert" className="form-error">
          {messageText(problem)}
        </p>
      )}
      {chosen.length > 0 && (
        <div>
          <button type="button" className="secondary" onClick={onPlanTrip}>
            {texts.plan(chosen.length)}
          </button>
        </div>
      )}
    </AccountSection>
  )
}

import { XIcon } from '@phosphor-icons/react'
import { useRef, useState } from 'react'

import { searchPlaces, type Match } from '@/api/visits'
import { messageText, placeName, useTexts } from '@/i18n'

import { MAX_TRIP_PLACES, type TripPlace } from './types'

interface PlacePickerProps {
  places: TripPlace[]
  onPlaces: (places: TripPlace[]) => void
  /** While the trip is planned, the chosen places stay as they were sent. */
  disabled: boolean
}

type Found = { matches: Match[] } | { problem: string }

/**
 * The places the traveler wants in the trip: found by name, or added from the favorites. It is
 * part of the trip form, so Enter searches here and does not send the form. Implements CR-19.
 */
export function PlacePicker({ places, onPlaces, disabled }: PlacePickerProps) {
  const t = useTexts()
  const [name, setName] = useState('')
  const [searching, setSearching] = useState(false)
  const [found, setFound] = useState<Found>()
  const input = useRef<HTMLInputElement>(null)
  // The last search; an answer to an earlier one, or to a name that changed, is dropped.
  const search = useRef(0)

  const full = places.length >= MAX_TRIP_PLACES
  const chosen = new Set(places.map((place) => place.place_id))
  const matches = found && 'matches' in found ? found.matches : undefined
  const open = matches?.filter((match) => !chosen.has(match.id))

  function change(value: string) {
    search.current += 1
    setName(value)
    setSearching(false)
    setFound(undefined)
  }

  async function find() {
    const q = name.trim()
    if (!q || searching || full || disabled) return
    const own = (search.current += 1)
    setSearching(true)
    setFound(undefined)
    const result = await searchPlaces(null, { q })
    if (own !== search.current) return
    setSearching(false)
    setFound(result.ok ? { matches: result.data.places } : { problem: result.message })
  }

  /** The button that was pressed goes away, so the focus moves to the field (NFR-20). */
  function put(next: TripPlace[]) {
    onPlaces(next)
    input.current?.focus()
  }

  return (
    <div className="place-picker">
      {places.length > 0 && (
        <ul className="trip-places">
          {places.map((place) => (
            <li key={place.place_id}>
              <span>{placeName(place)}</span>
              <button
                type="button"
                aria-label={t.form.removePlace(placeName(place))}
                disabled={disabled}
                onClick={() => put(places.filter((p) => p.place_id !== place.place_id))}
              >
                <XIcon size={14} weight="bold" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="place-search">
        <input
          ref={input}
          className="input"
          type="text"
          autoComplete="off"
          aria-label={t.form.places}
          placeholder={t.search.name}
          value={name}
          disabled={disabled}
          onChange={(e) => change(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== 'Enter' || e.nativeEvent.isComposing) return
            e.preventDefault()
            void find()
          }}
        />
        <button
          type="button"
          className="chip-button"
          disabled={disabled || searching || full || !name.trim()}
          onClick={() => void find()}
        >
          {searching ? t.search.searching : t.search.search}
        </button>
      </div>
      {/* Not a status: the form keeps one, for the planning. */}
      <div aria-live="polite">
        {full && <p className="hint">{t.form.placesFull(MAX_TRIP_PLACES)}</p>}
        {matches?.length === 0 && <p className="hint">{t.form.noPlaceFound}</p>}
      </div>
      {found && 'problem' in found && (
        <p role="alert" className="form-error">
          {messageText(found.problem)}
        </p>
      )}
      {!!open?.length && (
        <>
          <ul className="place-results">
            {open.map((match) => (
              <li key={match.id} className="found">
                <div>
                  <strong>{placeName(match)}</strong>
                  <p className="hint">{match.district}</p>
                </div>
                <button
                  type="button"
                  className="chip-button"
                  aria-label={t.search.addNamed(placeName(match))}
                  disabled={disabled || full}
                  onClick={() =>
                    put([
                      ...places,
                      { place_id: match.id, name: match.name, name_en: match.name_en },
                    ])
                  }
                >
                  {t.search.add}
                </button>
              </li>
            ))}
          </ul>
          <p className="hint">
            ©{' '}
            <a target="_blank" rel="noreferrer" href="https://www.openstreetmap.org/copyright">
              {t.common.osmContributors}
            </a>
          </p>
        </>
      )}
    </div>
  )
}

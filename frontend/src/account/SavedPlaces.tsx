import { lazy, Suspense } from 'react'

import { getSavedPlaces, type MyPlace } from '@/api/accountData'
import { placeName, useTexts } from '@/i18n'

import { AccountSection, WhenLoaded } from './AccountSection'
import { useAccountData } from './useAccountData'

const PlacesMap = lazy(() => import('./PlacesMap'))

/** The places by district, both in the order of the chosen language. */
function byDistrict(places: MyPlace[], locale: string): [string, MyPlace[]][] {
  const districts = new Map<string, MyPlace[]>()
  for (const place of places) {
    districts.set(place.district, [...(districts.get(place.district) ?? []), place])
  }
  return [...districts]
    .sort(([a], [b]) => a.localeCompare(b, 'tr'))
    .map(([district, items]) => [
      district,
      items.sort((a, b) => placeName(a).localeCompare(placeName(b), locale)),
    ])
}

/**
 * All places of the traveler's saved routes on one map, with the number of districts and places,
 * and as a list for everyone who cannot use the map. Implements CR-19 and NFR-20.
 */
export function SavedPlaces() {
  const t = useTexts()
  const { state, reload } = useAccountData(getSavedPlaces)
  return (
    <AccountSection id="places" title={t.account.places.title}>
      <WhenLoaded state={state} reload={reload}>
        {({ places, district_count }) =>
          places.length === 0 ? (
            <p className="hint">{t.account.places.none}</p>
          ) : (
            <>
              <p className="places-total">
                {t.account.places.total(district_count, places.length)}
              </p>
              <Suspense fallback={<div className="places-map" />}>
                <PlacesMap places={places} />
              </Suspense>
              <details className="places-list">
                <summary>{t.account.places.list}</summary>
                {byDistrict(places, t.locale).map(([district, items]) => (
                  <section key={district}>
                    <h3>{district}</h3>
                    <ul>
                      {items.map((place) => (
                        <li key={place.place_id}>{placeName(place)}</li>
                      ))}
                    </ul>
                  </section>
                ))}
              </details>
            </>
          )
        }
      </WhenLoaded>
    </AccountSection>
  )
}

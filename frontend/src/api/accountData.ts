/** What the account page asks the API about the traveler's own data (UI-08, CR-19). */
import { sendAuth } from './community'
import type { components } from './schema'

type Models = components['schemas']
export type MyPlaces = Models['MyPlaces']
export type MyPlace = Models['MyPlace']

/** The places of the traveler's saved routes, each once. */
export const getSavedPlaces = () =>
  sendAuth<MyPlaces>(
    'GET',
    '/api/v1/account/places',
    (v) => Array.isArray(v.places) && typeof v.district_count === 'number',
  )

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

export type DailyUsage = Models['DailyUsage']

/** The routes and assistant messages left today (FR-29). */
export const getUsage = () =>
  sendAuth<DailyUsage>(
    'GET',
    '/api/v1/account/usage',
    (v) => typeof v.routes?.left === 'number' && typeof v.messages?.left === 'number',
  )

export type OwnReview = Models['MyReview']
export type OwnReviews = Models['MyReviews']

/** The traveler's own reviews, last changed first (FR-67). */
export const getMyReviews = () =>
  sendAuth<OwnReviews>('GET', '/api/v1/account/reviews', (v) => Array.isArray(v.reviews))

export type AccountExport = Models['AccountExport']

/** The traveler's account, routes and reviews, for the download. */
export const getAccountExport = () =>
  sendAuth<AccountExport>(
    'GET',
    '/api/v1/account/export',
    (v) => !!v.account && Array.isArray(v.routes) && Array.isArray(v.reviews),
  )

export type Preferences = Required<Models['Preferences']>

const isPreferences = (v: Preferences) => Array.isArray(v.interests) && 'pace' in v

/** The traveler's usual choices for a new trip, empty until saved. */
export const getPreferences = () =>
  sendAuth<Preferences>('GET', '/api/v1/account/preferences', isPreferences)

export const savePreferences = (preferences: Preferences) =>
  sendAuth<Preferences>('PUT', '/api/v1/account/preferences', isPreferences, preferences)

export type Favorite = Models['Favorite']
type Favorites = Models['Favorites']

const FAVORITES_URL = '/api/v1/account/favorites'
const isFavorites = (v: Favorites) => Array.isArray(v.favorites)

/** The favorite places, last added first; a change answers with the new list. */
export const getFavorites = () => sendAuth<Favorites>('GET', FAVORITES_URL, isFavorites)
export const addFavorite = (placeId: number) =>
  sendAuth<Favorites>('PUT', `${FAVORITES_URL}/${placeId}`, isFavorites)
export const removeFavorite = (placeId: number) =>
  sendAuth<Favorites>('DELETE', `${FAVORITES_URL}/${placeId}`, isFavorites)

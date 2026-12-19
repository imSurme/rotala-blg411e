import { withSession } from '@/auth/session'
import { en } from '@/i18n/en'
import { CONNECTION_FAILED, detailMessage, readJson, request } from './http'
import type { components } from './schema'

type Models = components['schemas']
export type PublicReview = Models['PublicReviewItem']
export type PlaceReviews = Models['PlaceReviewsResponse']
export type MyReview = Models['MyReviewResponse']
export type ReviewMutation = Models['PlaceReviewMutationResponse']
export type ReviewSummary = Models['PlaceReviewSummary']
export type FavoritePlace = Models['FavoritePlaceItem']
export type FavoriteList = Models['FavoriteListResponse']
export type FavoriteStatus = Models['FavoriteStatusResponse']

export type CommunityError = { ok: false; message: string; loginNeeded?: boolean }
export type CommunityResult<T> = { ok: true; data: T } | CommunityError

async function sendPublic<T>(
  url: string,
  valid: (value: T) => boolean,
): Promise<CommunityResult<T>> {
  const res = await request('GET', url)
  if (!res) return { ok: false, message: CONNECTION_FAILED }
  const value = await readJson(res)
  if (res.ok && value && valid(value as T)) return { ok: true, data: value as T }
  return { ok: false, message: detailMessage(value) }
}

async function sendAuth<T>(
  method: 'GET' | 'PUT' | 'DELETE',
  url: string,
  valid: (value: T) => boolean,
  body?: unknown,
): Promise<CommunityResult<T>> {
  const { current, result } = await withSession(async (token) => {
    const res = await request(method, url, { token, body })
    if (!res) return { ok: false as const, message: CONNECTION_FAILED }
    const value = await readJson(res)
    if (res.ok && value && valid(value as T)) return { ok: true as const, data: value as T }
    const field = (value as { detail?: { msg?: unknown }[] } | null)?.detail?.[0]?.msg
    return {
      ok: false as const,
      loginNeeded: res.status === 401,
      message: res.status === 422 && typeof field === 'string' ? field : detailMessage(value),
    }
  })
  return current ? result : { ok: false, message: en.messages.logInAgain, loginNeeded: true }
}

export function getPlaceReviews(placeId: number, limit = 20, offset = 0) {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  return sendPublic<PlaceReviews>(
    `/api/v1/places/${placeId}/reviews?${query}`,
    (v) => v.place_id === placeId && Array.isArray(v.reviews),
  )
}

export function getMyReview(placeId: number) {
  return sendAuth<MyReview>(
    'GET',
    `/api/v1/places/${placeId}/reviews/me`,
    (v) => v.place_id === placeId && 'review' in v,
  )
}

export function saveMyReview(placeId: number, rating: number, comment: string | null) {
  return sendAuth<ReviewMutation>(
    'PUT',
    `/api/v1/places/${placeId}/reviews/me`,
    (v) => v.place_id === placeId && !!v.review,
    { rating, comment } satisfies Models['ReviewUpsertRequest'],
  )
}

export function deleteMyReview(placeId: number) {
  return sendAuth<ReviewSummary>(
    'DELETE',
    `/api/v1/places/${placeId}/reviews/me`,
    (v) => v.place_id === placeId && typeof v.review_count === 'number',
  )
}

export function listFavorites() {
  return sendAuth<FavoriteList>('GET', '/api/v1/favorites', (v) => Array.isArray(v.favorites))
}

export function addFavorite(placeId: number) {
  return sendAuth<FavoriteStatus>(
    'PUT',
    `/api/v1/favorites/${placeId}`,
    (v) => v.place_id === placeId && v.is_favorite === true,
  )
}

export function removeFavorite(placeId: number) {
  return sendAuth<FavoriteStatus>(
    'DELETE',
    `/api/v1/favorites/${placeId}`,
    (v) => v.place_id === placeId && v.is_favorite === false,
  )
}

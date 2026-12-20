import { HeartIcon, StarIcon, TrashIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'

import {
  addFavorite,
  deleteMyReview,
  getMyReview,
  getPlaceReviews,
  listFavorites,
  removeFavorite,
  saveMyReview,
  type PlaceReviews,
  type PublicReview,
} from '@/api/community'
import { messageText, useTexts } from '@/i18n'

const MAX_COMMENT = 1000
const PAGE_SIZE = 20
const STARS = [1, 2, 3, 4, 5] as const

type ReviewLoadState =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready'; data: PlaceReviews }

type MyReviewLoadState =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready' }

type FavoriteLoadState =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready'; isFavorite: boolean }

/**
 * Place favorites toggle and star-rating review panel inside VisitDialog (FR-67, FR-68, #173).
 *
 * Public reviews, the traveler's own review and favorites load independently so retrying one never
 * resets a draft being typed. Stale responses are ignored via request sequence counters.
 */
export function PlaceCommunity({ placeId }: { placeId: number }) {
  const t = useTexts()
  const [reviews, setReviews] = useState<ReviewLoadState>({ status: 'loading' })
  const [loadingMore, setLoadingMore] = useState(false)
  const [refreshError, setRefreshError] = useState<string | null>(null)

  const [myLoad, setMyLoad] = useState<MyReviewLoadState>({ status: 'loading' })
  const [myReview, setMyReview] = useState<PublicReview | null>(null)
  const [rating, setRating] = useState<number>(0)
  const [comment, setComment] = useState('')
  const dirtyRef = useRef(false)

  const [submitting, setSubmitting] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [formNotice, setFormNotice] = useState<string | null>(null)

  const [favState, setFavState] = useState<FavoriteLoadState>({ status: 'loading' })
  const [favBusy, setFavBusy] = useState(false)
  const [favError, setFavError] = useState<string | null>(null)

  const pubSeq = useRef(0)
  const meSeq = useRef(0)
  const favSeq = useRef(0)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const loadPublic = useCallback(
    async (limit = PAGE_SIZE) => {
      const seq = ++pubSeq.current
      if (limit <= PAGE_SIZE) setReviews({ status: 'loading' })
      setRefreshError(null)
      const res = await getPlaceReviews(placeId, limit, 0)
      if (!mounted.current || seq !== pubSeq.current) return
      if (res.ok) setReviews({ status: 'ready', data: res.data })
      else setReviews({ status: 'failed', message: res.message })
    },
    [placeId],
  )

  const refreshPublicAfterChange = useCallback(async () => {
    const seq = ++pubSeq.current
    setRefreshError(null)
    const currentLimit =
      reviews.status === 'ready'
        ? Math.min(50, Math.max(PAGE_SIZE, reviews.data.reviews.length))
        : PAGE_SIZE
    const res = await getPlaceReviews(placeId, currentLimit, 0)
    if (!mounted.current || seq !== pubSeq.current) return
    if (res.ok) setReviews({ status: 'ready', data: res.data })
    else setRefreshError(res.message)
  }, [placeId, reviews])

  const loadMine = useCallback(async () => {
    const seq = ++meSeq.current
    setMyLoad({ status: 'loading' })
    const res = await getMyReview(placeId)
    if (!mounted.current || seq !== meSeq.current) return
    if (!res.ok) {
      setMyLoad({ status: 'failed', message: res.message })
      return
    }
    setMyLoad({ status: 'ready' })
    setMyReview(res.data.review ?? null)
    if (!dirtyRef.current) {
      setRating(res.data.review?.rating ?? 0)
      setComment(res.data.review?.comment ?? '')
    }
  }, [placeId])

  const loadFavorite = useCallback(async () => {
    const seq = ++favSeq.current
    setFavState({ status: 'loading' })
    setFavError(null)
    const res = await listFavorites()
    if (!mounted.current || seq !== favSeq.current) return
    if (!res.ok) {
      setFavState({ status: 'failed', message: res.message })
      return
    }
    setFavState({
      status: 'ready',
      isFavorite: res.data.favorites.some((f) => f.place_id === placeId),
    })
  }, [placeId])

  useEffect(() => {
    dirtyRef.current = false
    void loadPublic()
    void loadMine()
    void loadFavorite()
  }, [loadPublic, loadMine, loadFavorite])

  async function showMore() {
    if (reviews.status !== 'ready' || loadingMore) return
    const seq = ++pubSeq.current
    setLoadingMore(true)
    setRefreshError(null)
    const res = await getPlaceReviews(placeId, PAGE_SIZE, reviews.data.reviews.length)
    if (!mounted.current) return
    setLoadingMore(false)
    if (seq !== pubSeq.current) return
    if (!res.ok) {
      setRefreshError(res.message)
      return
    }
    setReviews((prev) => {
      if (prev.status !== 'ready') return { status: 'ready', data: res.data }
      const seen = new Set(prev.data.reviews.map((item) => item.id))
      return {
        status: 'ready',
        data: {
          ...res.data,
          reviews: [...prev.data.reviews, ...res.data.reviews.filter((item) => !seen.has(item.id))],
        },
      }
    })
  }

  async function toggleFavorite() {
    if (favState.status !== 'ready' || favBusy) return
    const next = !favState.isFavorite
    setFavBusy(true)
    setFavError(null)
    setFavState({ status: 'ready', isFavorite: next })
    const res = next ? await addFavorite(placeId) : await removeFavorite(placeId)
    if (!mounted.current) return
    setFavBusy(false)
    if (!res.ok) {
      setFavState({ status: 'ready', isFavorite: !next })
      setFavError(res.message)
    }
  }

  async function submitReview(e: FormEvent) {
    e.preventDefault()
    if (myLoad.status !== 'ready' || submitting || deleting) return
    if (rating < 1 || rating > 5) {
      setFormError(t.reviews.chooseRating)
      return
    }
    setSubmitting(true)
    setFormError(null)
    setFormNotice(null)
    const trimmed = comment.trim()
    const res = await saveMyReview(placeId, rating, trimmed ? trimmed : null)
    if (!mounted.current) return
    setSubmitting(false)
    if (!res.ok) {
      setFormError(res.message)
      return
    }
    dirtyRef.current = false
    setMyReview(res.data.review)
    setRating(res.data.review.rating)
    setComment(res.data.review.comment ?? '')
    setFormNotice(t.reviews.saved)
    await refreshPublicAfterChange()
  }

  async function removeReview() {
    if (myLoad.status !== 'ready' || submitting || deleting || !myReview) return
    setDeleting(true)
    setFormError(null)
    setFormNotice(null)
    const res = await deleteMyReview(placeId)
    if (!mounted.current) return
    setDeleting(false)
    if (!res.ok) {
      setFormError(res.message)
      return
    }
    dirtyRef.current = false
    setMyReview(null)
    setRating(0)
    setComment('')
    setFormNotice(t.reviews.deleted)
    await refreshPublicAfterChange()
  }

  const formReady = myLoad.status === 'ready'
  const isFavorite = favState.status === 'ready' && favState.isFavorite
  const hasMore = reviews.status === 'ready' && reviews.data.reviews.length < reviews.data.review_count

  return (
    <section className="place-community" aria-label={t.reviews.heading}>
      <div className="favorite-row">
        <button
          type="button"
          className={`favorite-toggle${isFavorite ? ' is-favorite' : ''}`}
          aria-pressed={isFavorite}
          disabled={favState.status !== 'ready' || favBusy}
          onClick={toggleFavorite}
        >
          <HeartIcon size={18} weight={isFavorite ? 'fill' : 'regular'} aria-hidden="true" />
          <span>
            {favState.status === 'loading'
              ? t.favorites.loading
              : isFavorite
                ? t.favorites.saved
                : t.favorites.add}
          </span>
        </button>
        {favState.status === 'failed' && (
          <p role="alert" className="form-error">
            {messageText(favState.message)}{' '}
            <button type="button" className="inline-link" onClick={loadFavorite}>
              {t.common.tryAgain}
            </button>
          </p>
        )}
        {favError && (
          <p role="alert" className="form-error">
            {messageText(favError)}
          </p>
        )}
      </div>

      <h3>{t.reviews.heading}</h3>

      {reviews.status === 'loading' && (
        <p role="status" className="hint">
          {t.reviews.loading}
        </p>
      )}
      {reviews.status === 'failed' && (
        <p role="alert" className="form-error">
          {messageText(reviews.message)}{' '}
          <button type="button" className="inline-link" onClick={() => loadPublic()}>
            {t.common.tryAgain}
          </button>
        </p>
      )}
      {reviews.status === 'ready' && (
        <p className="review-summary">
          {reviews.data.review_count === 0 || reviews.data.average_rating == null ? (
            t.reviews.empty
          ) : (
            <>
              <StarIcon size={16} weight="fill" aria-hidden="true" className="star-filled" />{' '}
              {t.reviews.average(reviews.data.average_rating, reviews.data.review_count)}
            </>
          )}
        </p>
      )}
      {refreshError && (
        <p role="alert" className="form-error">
          {messageText(refreshError)}{' '}
          <button type="button" className="inline-link" onClick={refreshPublicAfterChange}>
            {t.common.tryAgain}
          </button>
        </p>
      )}

      {myLoad.status === 'loading' && (
        <p role="status" className="hint">
          {t.reviews.loading}
        </p>
      )}
      {myLoad.status === 'failed' && (
        <p role="alert" className="form-error">
          {messageText(myLoad.message)}{' '}
          <button type="button" className="inline-link" onClick={loadMine}>
            {t.common.tryAgain}
          </button>
        </p>
      )}

      <form className="review-form" onSubmit={submitReview}>
        <fieldset className="star-picker" disabled={!formReady || submitting || deleting}>
          <legend>{t.reviews.yourRating}</legend>
          <div className="star-buttons">
            {STARS.map((value) => (
              <button
                key={value}
                type="button"
                className={`star-btn${value <= rating ? ' active' : ''}`}
                aria-label={t.reviews.starLabel(value)}
                aria-pressed={rating === value}
                disabled={!formReady || submitting || deleting}
                onClick={() => {
                  dirtyRef.current = true
                  setRating(value)
                  setFormError(null)
                }}
              >
                <StarIcon size={22} weight={value <= rating ? 'fill' : 'regular'} aria-hidden="true" />
              </button>
            ))}
          </div>
        </fieldset>

        <label className="field">
          <span>
            {t.reviews.commentLabel}{' '}
            <span className="hint">{t.reviews.charsLeft(comment.length, MAX_COMMENT)}</span>
          </span>
          <textarea
            className="input review-textarea"
            rows={3}
            maxLength={MAX_COMMENT}
            value={comment}
            placeholder={t.reviews.commentPlaceholder}
            disabled={!formReady || submitting || deleting}
            onChange={(e) => {
              dirtyRef.current = true
              setComment(e.target.value)
              setFormError(null)
            }}
          />
        </label>

        {formError && (
          <p role="alert" className="form-error">
            {messageText(formError)}
          </p>
        )}
        {formNotice && (
          <p role="status" className="hint">
            {formNotice}
          </p>
        )}

        <div className="review-actions">
          <button
            type="submit"
            className="button primary"
            disabled={!formReady || submitting || deleting}
          >
            {submitting ? t.reviews.saving : myReview ? t.reviews.update : t.reviews.save}
          </button>
          {myReview && (
            <button
              type="button"
              className="inline-link danger-link"
              disabled={!formReady || submitting || deleting}
              onClick={removeReview}
            >
              <TrashIcon size={15} aria-hidden="true" />
              {deleting ? t.reviews.deleting : t.reviews.remove}
            </button>
          )}
        </div>
      </form>

      {reviews.status === 'ready' && reviews.data.reviews.length > 0 && (
        <>
          <ul className="review-list">
            {reviews.data.reviews.map((item) => (
              <li key={item.id} className="review-card">
                <div className="review-card-head">
                  <span className="review-author">{t.reviews.authorLabel}</span>
                  <span
                    role="img"
                    className="review-stars"
                    aria-label={t.reviews.starLabel(item.rating)}
                  >
                    {STARS.map((n) => (
                      <StarIcon
                        key={n}
                        size={14}
                        weight={n <= item.rating ? 'fill' : 'regular'}
                        aria-hidden="true"
                        className={n <= item.rating ? 'star-filled' : 'star-empty'}
                      />
                    ))}
                  </span>
                </div>
                {item.comment && <p className="review-body">{item.comment}</p>}
              </li>
            ))}
          </ul>
          {hasMore && (
            <button
              type="button"
              className="inline-link show-more-reviews"
              disabled={loadingMore}
              onClick={showMore}
            >
              {loadingMore ? t.reviews.loading : t.reviews.showMore}
            </button>
          )}
        </>
      )}
    </section>
  )
}

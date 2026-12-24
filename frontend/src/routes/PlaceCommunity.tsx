import { StarIcon, TrashIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'

import {
  deleteMyReview,
  getMyReview,
  getPlaceReviews,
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
  | { status: 'ready'; data: PlaceReviews; exhausted: boolean }

type MyReviewLoadState =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready' }

function formatReviewDate(iso: string, locale: string): string {
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return ''
  return new Intl.DateTimeFormat(locale, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(parsed)
}

/**
 * Place star-rating and review panel inside VisitDialog (WBS-12.1, FR-67, FR-68, #173).
 *
 * Public reviews and the traveler's own review load independently so retrying one never resets a
 * draft being typed. On a deactivated place (`isActive === false`), only the traveler's existing
 * review is shown with a delete action (Q-98 f / FR-17).
 */
export function PlaceCommunity({
  placeId,
  isActive = true,
}: {
  placeId: number
  isActive?: boolean
}) {
  const t = useTexts()
  const [reviews, setReviews] = useState<ReviewLoadState>({ status: 'loading' })
  const [loadingMore, setLoadingMore] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshError, setRefreshError] = useState<string | null>(null)

  const [myLoad, setMyLoad] = useState<MyReviewLoadState>({ status: 'loading' })
  const [myReview, setMyReview] = useState<PublicReview | null>(null)
  const [rating, setRating] = useState<number>(0)
  const [hovered, setHovered] = useState<number>(0)
  const [comment, setComment] = useState('')
  const dirtyRef = useRef(false)

  const [submitting, setSubmitting] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [formNotice, setFormNotice] = useState<string | null>(null)

  const pubSeq = useRef(0)
  const meSeq = useRef(0)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const loadPublic = useCallback(
    async (limit = PAGE_SIZE) => {
      if (!isActive) return
      const seq = ++pubSeq.current
      if (limit <= PAGE_SIZE) setReviews({ status: 'loading' })
      setRefreshError(null)
      const res = await getPlaceReviews(placeId, limit, 0)
      if (!mounted.current || seq !== pubSeq.current) return
      if (res.ok) {
        const exhausted =
          res.data.reviews.length < limit || res.data.reviews.length >= res.data.review_count
        setReviews({ status: 'ready', data: res.data, exhausted })
      } else {
        setReviews({ status: 'failed', message: res.message })
      }
    },
    [placeId, isActive],
  )

  const refreshPublicAfterChange = useCallback(async () => {
    if (!isActive) return
    const seq = ++pubSeq.current
    setRefreshing(true)
    setRefreshError(null)
    const currentLimit =
      reviews.status === 'ready'
        ? Math.min(50, Math.max(PAGE_SIZE, reviews.data.reviews.length))
        : PAGE_SIZE
    const res = await getPlaceReviews(placeId, currentLimit, 0)
    if (!mounted.current) return
    if (seq !== pubSeq.current) {
      setRefreshing(false)
      return
    }
    setRefreshing(false)
    if (res.ok) {
      const exhausted =
        res.data.reviews.length < currentLimit || res.data.reviews.length >= res.data.review_count
      setReviews({ status: 'ready', data: res.data, exhausted })
    } else if (reviews.status === 'loading') {
      setReviews({ status: 'failed', message: res.message })
    } else {
      setRefreshError(res.message)
    }
  }, [placeId, isActive, reviews])

  const loadMine = useCallback(async () => {
    const seq = ++meSeq.current
    setMyLoad({ status: 'loading' })
    const res = await getMyReview(placeId)
    if (!mounted.current || seq !== meSeq.current) return
    if (!res.ok) {
      if (!isActive && res.status === 404) {
        setMyLoad({ status: 'ready' })
        setMyReview(null)
        return
      }
      setMyLoad({ status: 'failed', message: res.message })
      return
    }
    setMyLoad({ status: 'ready' })
    setMyReview(res.data.review ?? null)
    if (!dirtyRef.current) {
      setRating(res.data.review?.rating ?? 0)
      setComment(res.data.review?.comment ?? '')
    }
  }, [placeId, isActive])

  useEffect(() => {
    dirtyRef.current = false
    if (isActive) void loadPublic()
    void loadMine()
  }, [isActive, loadPublic, loadMine])

  async function showMore() {
    if (reviews.status !== 'ready' || loadingMore || refreshing) return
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
    const fetchedCount = res.data.reviews.length
    setReviews((prev) => {
      if (prev.status !== 'ready') {
        return {
          status: 'ready',
          data: res.data,
          exhausted: fetchedCount < PAGE_SIZE || fetchedCount >= res.data.review_count,
        }
      }
      const seen = new Set(prev.data.reviews.map((item) => item.id))
      const combined = [...prev.data.reviews, ...res.data.reviews.filter((item) => !seen.has(item.id))]
      const exhausted = fetchedCount < PAGE_SIZE || combined.length >= res.data.review_count
      return {
        status: 'ready',
        data: { ...res.data, reviews: combined },
        exhausted,
      }
    })
  }

  async function submitReview(e: FormEvent) {
    e.preventDefault()
    if (!isActive || myLoad.status !== 'ready' || submitting || deleting) return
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

  if (!isActive) {
    return (
      <section className="place-community" aria-label={t.reviews.heading}>
        <div className="review-section-head">
          <h3>{t.reviews.heading}</h3>
        </div>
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
        {myLoad.status === 'ready' && !myReview && !formNotice && (
          <p className="hint">{t.reviews.inactiveUnavailable}</p>
        )}
        {myLoad.status === 'ready' && myReview && (
          <div className="review-card review-card-own">
            <div className="review-card-head">
              <span className="review-author">{t.reviews.yourReview}</span>
              <span
                role="img"
                className="review-stars"
                aria-label={t.reviews.starLabel(myReview.rating)}
              >
                {STARS.map((n) => (
                  <StarIcon
                    key={n}
                    size={15}
                    weight={n <= myReview.rating ? 'fill' : 'regular'}
                    aria-hidden="true"
                    className={n <= myReview.rating ? 'star-filled' : 'star-empty'}
                  />
                ))}
              </span>
            </div>
            {myReview.comment && <p className="review-body">{myReview.comment}</p>}
            <p className="hint">{t.reviews.inactiveDeleteOnly}</p>
            <div className="review-actions">
              <button
                type="button"
                className="inline-link danger-link"
                disabled={deleting}
                onClick={removeReview}
              >
                <TrashIcon size={15} aria-hidden="true" />
                {deleting ? t.reviews.deleting : t.reviews.remove}
              </button>
            </div>
          </div>
        )}
      </section>
    )
  }

  const formReady = myLoad.status === 'ready'
  const activeStar = hovered || rating
  const hasMore =
    reviews.status === 'ready' &&
    !reviews.exhausted &&
    reviews.data.reviews.length < reviews.data.review_count

  return (
    <section className="place-community" aria-label={t.reviews.heading}>
      <div className="review-section-head">
        <h3>{t.reviews.heading}</h3>
        {reviews.status === 'ready' &&
          reviews.data.review_count > 0 &&
          reviews.data.average_rating != null && (
            <div className="review-score-badge">
              <StarIcon size={16} weight="fill" aria-hidden="true" className="star-filled" />
              <span className="review-score-value">
                {t.reviews.average(reviews.data.average_rating, reviews.data.review_count)}
              </span>
            </div>
          )}
      </div>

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
      {reviews.status === 'ready' &&
        (reviews.data.review_count === 0 || reviews.data.average_rating == null) && (
          <p className="review-empty-box hint">{t.reviews.empty}</p>
        )}
      {refreshError && (
        <p role="alert" className="form-error">
          {messageText(refreshError)}{' '}
          <button type="button" className="inline-link" onClick={refreshPublicAfterChange}>
            {t.common.tryAgain}
          </button>
        </p>
      )}

      <div className="review-form-panel">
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
            <div className="star-buttons" onMouseLeave={() => setHovered(0)}>
              {STARS.map((value) => (
                <button
                  key={value}
                  type="button"
                  className={`star-btn${value <= activeStar ? ' active' : ''}`}
                  aria-label={t.reviews.starLabel(value)}
                  aria-pressed={rating === value}
                  disabled={!formReady || submitting || deleting}
                  onMouseEnter={() => setHovered(value)}
                  onFocus={() => setHovered(value)}
                  onBlur={() => setHovered(0)}
                  onClick={() => {
                    dirtyRef.current = true
                    setRating(value)
                    setFormError(null)
                  }}
                >
                  <StarIcon
                    size={24}
                    weight={value <= activeStar ? 'fill' : 'regular'}
                    aria-hidden="true"
                  />
                </button>
              ))}
            </div>
          </fieldset>

          <label className="field review-comment-field">
            <span className="review-comment-label-row">
              <span>{t.reviews.commentLabel}</span>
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
            <p role="status" className="hint review-notice">
              {formNotice}
            </p>
          )}

          <div className="review-actions">
            <button
              type="submit"
              className="chip-button chip-primary"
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
      </div>

      {reviews.status === 'ready' && reviews.data.reviews.length > 0 && (
        <div className="review-list-wrap">
          <ul className="review-list">
            {reviews.data.reviews.map((item) => {
              const dateLabel = formatReviewDate(item.created_at, t.locale)
              return (
                <li key={item.id} className="review-card">
                  <div className="review-card-head">
                    <div className="review-meta">
                      <span className="review-author">{t.reviews.authorLabel}</span>
                      {dateLabel && <span className="review-date hint">{dateLabel}</span>}
                    </div>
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
              )
            })}
          </ul>
          {hasMore && (
            <button
              type="button"
              className="inline-link show-more-reviews"
              disabled={loadingMore || refreshing}
              onClick={showMore}
            >
              {loadingMore ? t.reviews.loading : t.reviews.showMore}
            </button>
          )}
        </div>
      )}
    </section>
  )
}

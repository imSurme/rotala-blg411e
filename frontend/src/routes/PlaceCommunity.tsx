import { HeartIcon, StarIcon, TrashIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useState, type FormEvent } from 'react'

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
const STARS = [1, 2, 3, 4, 5] as const

type ReviewLoadState =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready'; data: PlaceReviews }

/**
 * Place favorites toggle and star-rating review panel inside VisitDialog (FR-67, FR-68, #173).
 *
 * Review text is rendered strictly as plain text. Unsent form values stay in place on error so
 * the traveler can retry without retyping.
 */
export function PlaceCommunity({ placeId }: { placeId: number }) {
  const t = useTexts()
  const [reviews, setReviews] = useState<ReviewLoadState>({ status: 'loading' })
  const [myReview, setMyReview] = useState<PublicReview | null>(null)
  const [rating, setRating] = useState<number>(0)
  const [comment, setComment] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [formNotice, setFormNotice] = useState<string | null>(null)
  const [isFavorite, setIsFavorite] = useState(false)
  const [favBusy, setFavBusy] = useState(false)
  const [favError, setFavError] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setReviews({ status: 'loading' })
    const [pubRes, meRes, favRes] = await Promise.all([
      getPlaceReviews(placeId),
      getMyReview(placeId),
      listFavorites(),
    ])
    if (pubRes.ok) setReviews({ status: 'ready', data: pubRes.data })
    else setReviews({ status: 'failed', message: pubRes.message })

    if (meRes.ok) {
      setMyReview(meRes.data.review ?? null)
      setRating(meRes.data.review?.rating ?? 0)
      setComment(meRes.data.review?.comment ?? '')
    }
    if (favRes.ok) {
      setIsFavorite(favRes.data.favorites.some((f) => f.place_id === placeId))
    }
  }, [placeId])

  useEffect(() => {
    let active = true
    ;(async () => {
      if (!active) return
      await loadAll()
    })()
    return () => {
      active = false
    }
  }, [loadAll])

  async function toggleFavorite() {
    if (favBusy) return
    setFavBusy(true)
    setFavError(null)
    const next = !isFavorite
    setIsFavorite(next)
    const res = next ? await addFavorite(placeId) : await removeFavorite(placeId)
    setFavBusy(false)
    if (!res.ok) {
      setIsFavorite(!next)
      setFavError(res.message)
    }
  }

  async function submitReview(e: FormEvent) {
    e.preventDefault()
    if (submitting || deleting) return
    if (rating < 1 || rating > 5) {
      setFormError(t.reviews.chooseRating)
      return
    }
    setSubmitting(true)
    setFormError(null)
    setFormNotice(null)
    const trimmed = comment.trim()
    const res = await saveMyReview(placeId, rating, trimmed ? trimmed : null)
    setSubmitting(false)
    if (!res.ok) {
      setFormError(res.message)
      return
    }
    setMyReview(res.data.review)
    setRating(res.data.review.rating)
    setComment(res.data.review.comment ?? '')
    setFormNotice(t.reviews.saved)
    const refreshed = await getPlaceReviews(placeId)
    if (refreshed.ok) setReviews({ status: 'ready', data: refreshed.data })
  }

  async function removeReview() {
    if (submitting || deleting || !myReview) return
    setDeleting(true)
    setFormError(null)
    setFormNotice(null)
    const res = await deleteMyReview(placeId)
    setDeleting(false)
    if (!res.ok) {
      setFormError(res.message)
      return
    }
    setMyReview(null)
    setRating(0)
    setComment('')
    setFormNotice(t.reviews.deleted)
    const refreshed = await getPlaceReviews(placeId)
    if (refreshed.ok) setReviews({ status: 'ready', data: refreshed.data })
  }

  return (
    <section className="place-community" aria-label={t.reviews.heading}>
      <div className="favorite-row">
        <button
          type="button"
          className={`favorite-toggle${isFavorite ? ' is-favorite' : ''}`}
          aria-pressed={isFavorite}
          disabled={favBusy}
          onClick={toggleFavorite}
        >
          <HeartIcon size={18} weight={isFavorite ? 'fill' : 'regular'} aria-hidden="true" />
          <span>{isFavorite ? t.favorites.saved : t.favorites.add}</span>
        </button>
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
          <button type="button" className="inline-link" onClick={loadAll}>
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

      <form className="review-form" onSubmit={submitReview}>
        <fieldset className="star-picker">
          <legend>{t.reviews.yourRating}</legend>
          <div className="star-buttons">
            {STARS.map((value) => (
              <button
                key={value}
                type="button"
                className={`star-btn${value <= rating ? ' active' : ''}`}
                aria-label={t.reviews.starLabel(value)}
                aria-pressed={rating === value}
                disabled={submitting || deleting}
                onClick={() => {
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
            disabled={submitting || deleting}
            onChange={(e) => {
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
          <button type="submit" className="button primary" disabled={submitting || deleting}>
            {submitting ? t.reviews.saving : myReview ? t.reviews.update : t.reviews.save}
          </button>
          {myReview && (
            <button
              type="button"
              className="inline-link danger-link"
              disabled={submitting || deleting}
              onClick={removeReview}
            >
              <TrashIcon size={15} aria-hidden="true" />
              {deleting ? t.reviews.deleting : t.reviews.remove}
            </button>
          )}
        </div>
      </form>

      {reviews.status === 'ready' && reviews.data.reviews.length > 0 && (
        <ul className="review-list">
          {reviews.data.reviews.map((item) => (
            <li key={item.id} className="review-card">
              <div className="review-card-head">
                <span className="review-author">{t.reviews.authorLabel}</span>
                <span className="review-stars" aria-label={t.reviews.starLabel(item.rating)}>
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
      )}
    </section>
  )
}

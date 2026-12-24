import { StarIcon } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'

import { getMyReviews, type OwnReview } from '@/api/accountData'
import { deleteMyReview, saveMyReview } from '@/api/community'
import { messageText, placeName, useTexts } from '@/i18n'

import { AccountSection, WhenLoaded } from './AccountSection'
import { focusSection } from './focusSection'
import { useAccountData } from './useAccountData'

const MAX_COMMENT = 1000
const STARS = [1, 2, 3, 4, 5] as const

/**
 * The traveler's own ratings and reviews, to change or delete here; the answer replaces only the
 * row it is about. Implements FR-74, FR-67 and FR-17.
 */
export function MyReviews() {
  const t = useTexts()
  const { state, reload, change } = useAccountData(getMyReviews)
  return (
    <AccountSection id="reviews" title={t.account.reviews.title}>
      <WhenLoaded state={state} reload={reload}>
        {({ reviews }) =>
          reviews.length === 0 ? (
            <p className="hint">{t.account.reviews.none}</p>
          ) : (
            <ul className="account-list">
              {reviews.map((review) => (
                <ReviewRow
                  key={review.place_id}
                  review={review}
                  onSaved={(next) =>
                    change((data) => ({
                      reviews: data.reviews.map((r) => (r.place_id === next.place_id ? next : r)),
                    }))
                  }
                  onDeleted={() => {
                    change((data) => ({
                      reviews: data.reviews.filter((r) => r.place_id !== review.place_id),
                    }))
                    focusSection('reviews')
                  }}
                />
              ))}
            </ul>
          )
        }
      </WhenLoaded>
    </AccountSection>
  )
}

type Mode = 'view' | 'editing' | 'confirming'

interface ReviewRowProps {
  review: OwnReview
  onSaved: (review: OwnReview) => void
  onDeleted: () => void
}

/** The focus moves into the open form and back to its button, as in "My routes" (NFR-20). */
function ReviewRow({ review, onSaved, onDeleted }: ReviewRowProps) {
  const t = useTexts()
  const name = placeName(review)
  const [mode, setMode] = useState<Mode>('view')
  const [rating, setRating] = useState(review.rating)
  const [comment, setComment] = useState(review.comment ?? '')
  const [problem, setProblem] = useState<string>()
  const [busy, setBusy] = useState(false)
  const editButton = useRef<HTMLButtonElement>(null)
  const deleteButton = useRef<HTMLButtonElement>(null)
  const cancelButton = useRef<HTMLButtonElement>(null)
  const textarea = useRef<HTMLTextAreaElement>(null)
  const returnTo = useRef<Mode>('view')

  useEffect(() => {
    if (mode === 'editing') textarea.current?.focus()
    else if (mode === 'confirming') cancelButton.current?.focus()
    else if (returnTo.current === 'editing') editButton.current?.focus()
    else if (returnTo.current === 'confirming') deleteButton.current?.focus()
    returnTo.current = mode
  }, [mode])

  function open(next: Mode) {
    setRating(review.rating)
    setComment(review.comment ?? '')
    setProblem(undefined)
    setMode(next)
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setProblem(undefined)
    const result = await saveMyReview(review.place_id, rating, comment.trim() || null)
    setBusy(false)
    if (!result.ok) return setProblem(result.message)
    const saved = result.data.review
    onSaved({
      ...review,
      rating: saved.rating,
      comment: saved.comment ?? null,
      updated_at: saved.updated_at,
    })
    setMode('view')
  }

  async function remove() {
    if (busy) return
    setBusy(true)
    setProblem(undefined)
    const result = await deleteMyReview(review.place_id)
    setBusy(false)
    // 404: it was deleted elsewhere already, which is what was asked for.
    if (result.ok || result.status === 404) return onDeleted()
    setProblem(result.message)
  }

  return (
    <li>
      <h3>{name}</h3>
      {mode === 'editing' ? (
        <form className="review-form" onSubmit={save}>
          <fieldset className="star-picker" disabled={busy}>
            <legend>{t.reviews.yourRating}</legend>
            <div className="star-buttons">
              {STARS.map((value) => (
                <button
                  key={value}
                  type="button"
                  className={`star-btn${value <= rating ? ' active' : ''}`}
                  aria-label={t.reviews.starLabel(value)}
                  aria-pressed={rating === value}
                  onClick={() => setRating(value)}
                >
                  <StarIcon
                    size={24}
                    weight={value <= rating ? 'fill' : 'regular'}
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
              ref={textarea}
              className="input review-textarea"
              rows={3}
              maxLength={MAX_COMMENT}
              value={comment}
              disabled={busy}
              onChange={(e) => setComment(e.target.value)}
            />
          </label>
          <div className="route-actions">
            <button type="submit" className="chip-button chip-primary" disabled={busy}>
              {busy ? t.reviews.saving : t.common.save}
            </button>
            <button
              type="button"
              className="chip-button"
              disabled={busy}
              onClick={() => open('view')}
            >
              {t.common.cancel}
            </button>
          </div>
        </form>
      ) : (
        <>
          <span role="img" className="review-stars" aria-label={t.reviews.starLabel(review.rating)}>
            {STARS.map((n) => (
              <StarIcon
                key={n}
                size={15}
                weight={n <= review.rating ? 'fill' : 'regular'}
                aria-hidden="true"
                className={n <= review.rating ? 'star-filled' : 'star-empty'}
              />
            ))}
          </span>
          {review.comment && <p className="review-body">{review.comment}</p>}
          {!review.is_active && <p className="hint">{t.reviews.inactiveDeleteOnly}</p>}
        </>
      )}
      {mode === 'view' && (
        <div className="account-actions">
          {review.is_active && (
            <button
              ref={editButton}
              type="button"
              className="inline-link"
              aria-label={t.account.reviews.editOf(name)}
              onClick={() => open('editing')}
            >
              {t.account.reviews.edit}
            </button>
          )}
          <button
            ref={deleteButton}
            type="button"
            className="inline-link danger-link"
            aria-label={t.account.reviews.deleteOf(name)}
            onClick={() => open('confirming')}
          >
            {t.routes.delete}
          </button>
        </div>
      )}
      {mode === 'confirming' && (
        <div className="route-confirm">
          <p>{t.account.reviews.confirm(name)}</p>
          <div className="route-actions">
            <button
              type="button"
              className="chip-button chip-danger-solid"
              disabled={busy}
              onClick={() => void remove()}
            >
              {busy ? t.reviews.deleting : t.reviews.remove}
            </button>
            <button
              ref={cancelButton}
              type="button"
              className="chip-button"
              disabled={busy}
              onClick={() => open('view')}
            >
              {t.common.cancel}
            </button>
          </div>
        </div>
      )}
      {problem && (
        <p role="alert" className="form-error">
          {messageText(problem)}
        </p>
      )}
    </li>
  )
}

/**
 * What the site promises about ratings and the AI (CR-23, FR-68, NFR-16): the average of a place may
 * go to the assistant, the text of a review and who gave a rating never do.
 */
import { expect, it } from 'vitest'

import { en } from '@/i18n/en'
import { tr } from '@/i18n/tr'

it('says in the privacy notice what the AI gets of ratings, in both languages', () => {
  const english = en.auth.privacy.join(' ')
  expect(english).toContain('Review text is never sent to AI providers')
  expect(english).toContain('only the average rating of a place and its number of ratings may be')
  expect(english).toContain('Neither ratings nor review text is written to application logs')
  const turkish = tr.auth.privacy.join(' ')
  expect(turkish).toContain('Yorum metinleri yapay zekâ sağlayıcılarına hiçbir zaman gönderilmez')
  expect(turkish).toContain('yalnızca bir yerin ortalama puanı ve puan sayısı gönderilebilir')
  expect(turkish).toContain('uygulama günlüklerine yazılmaz')
})

it('keeps the author and the text on the list of what never goes to the AI', () => {
  expect(en.account.data.notSent).toContain('The text of your reviews, and which ratings are yours')
  expect(tr.account.data.notSent).toContain('Yorumlarının metni ve hangi puanı senin verdiğin')
  // The old promise covered every rating; the average is sent now.
  expect(en.account.data.notSent).not.toContain('Your ratings and reviews')
  expect(tr.account.data.notSent).not.toContain('Puanların ve yorumların')
})

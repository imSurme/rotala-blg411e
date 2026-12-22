import { useState } from 'react'

import { InterestIcon } from '@/trip/icons'
import type { Interest } from '@/trip/types'

/**
 * Landmark thumbnail in itinerary rows (#169, FR-55). Reserves 36x36 px to avoid layout shift and
 * restores the category icon cleanly if the image fails to load, without repeated requests.
 */
export function PlaceThumb({
  src,
  category,
}: {
  src: string | undefined
  category: Interest
}) {
  const [brokenSrc, setBrokenSrc] = useState<string>()
  if (!src || brokenSrc === src) return <InterestIcon interest={category} />
  return (
    <img
      src={src}
      alt=""
      width={36}
      height={36}
      loading="lazy"
      decoding="async"
      onError={() => setBrokenSrc(src)}
    />
  )
}

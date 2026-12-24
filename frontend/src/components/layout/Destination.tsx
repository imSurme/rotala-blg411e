import { FlightContext, landCover } from '@/motion/coverFlight'
import { useContext, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { useTexts } from '@/i18n'
import { MapPinIcon } from '@phosphor-icons/react'
import type { PlacePhotoInfo } from '@/assets/placePhoto'
import coast from '@/assets/istanbul.webp'
import galata from '@/assets/galata.webp'
import mosque from '@/assets/sultanahmet.webp'
import sophia from '@/assets/sophia.webp'

/** Decorative local Istanbul covers for UI-01, UI-02, UI-03 and UI-07. */
export function Destination({
  children,
  auth = false,
  photos,
}: {
  children: ReactNode
  auth?: boolean
  /** Photos over the cover, under the texts. */
  photos?: ReactNode
}) {
  const t = useTexts()
  return (
    <div className="destination">
      <img src={auth ? galata : coast} alt="" fetchPriority="high" />
      {photos}
      <div className="destination-content">
        <p className="country">
          <MapPinIcon weight="fill" aria-hidden="true" />
          {auth ? t.app.cityAndCountry : t.app.country}
        </p>
        {children}
      </div>
    </div>
  )
}

/** UI-07 / #169. Shows a verified photo from the route's own stops, falling back to a city cover. */
export function Cover({
  index = 0,
  routeId,
  detail = false,
  photo,
}: {
  index?: number
  routeId: string
  detail?: boolean
  photo?: PlacePhotoInfo
}) {
  const flight = useContext(FlightContext)
  const ref = useRef<HTMLImageElement>(null)
  const [failedSrc, setFailedSrc] = useState<string | undefined>(undefined)
  const fallback = [coast, mosque, galata, sophia][index % 4]
  const active = photo && failedSrc !== photo.src ? photo : undefined
  const src = active?.src ?? fallback

  useLayoutEffect(() => {
    const img = ref.current,
      source = flight?.current
    if (!img || !source || source.route !== routeId || source.toDetail !== detail) return
    if (detail && !active) img.src = source.src
    return landCover(img, source)
  }, [flight, routeId, detail, active])

  return (
    <img
      ref={ref}
      className="cover"
      loading={detail ? 'eager' : 'lazy'}
      alt=""
      title={active?.requiresCredit ? `${active.subject} — ${active.artist} (${active.license})` : undefined}
      src={src}
      onError={active ? () => setFailedSrc(active.src) : undefined}
    />
  )
}

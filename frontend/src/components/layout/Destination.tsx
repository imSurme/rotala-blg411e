import { FlightContext, landCover } from '@/motion/coverFlight'
import { useContext, useLayoutEffect, useRef, type ReactNode } from 'react'
import { useTexts } from '@/i18n'
import { MapPinIcon } from '@phosphor-icons/react'
import coast from '@/assets/istanbul.webp'
import galata from '@/assets/galata.webp'
import mosque from '@/assets/sultanahmet.webp'
import sophia from '@/assets/sophia.webp'

/** Decorative local Istanbul covers for UI-01, UI-02, UI-03 and UI-07. */
export function Destination({ children, auth = false }: { children: ReactNode; auth?: boolean }) {
  const t = useTexts()
  return (
    <div className="destination">
      <img src={auth ? galata : coast} alt="" fetchPriority="high" />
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

/** UI-07. Covers represent the destination, not a claim about a particular stop. */
export function Cover({
  index = 0,
  routeId,
  detail = false,
}: {
  index?: number
  routeId: string
  detail?: boolean
}) {
  const flight = useContext(FlightContext)
  const ref = useRef<HTMLImageElement>(null)
  useLayoutEffect(() => {
    const photo = ref.current,
      source = flight?.current
    if (!photo || !source || source.route !== routeId || source.toDetail !== detail) return
    if (detail) photo.src = source.src
    return landCover(photo, source)
  }, [flight, routeId, detail])
  return (
    <img
      ref={ref}
      className="cover"
      loading={detail ? 'eager' : 'lazy'}
      alt=""
      src={[coast, mosque, galata, sophia][index % 4]}
    />
  )
}

import { CheckCircleIcon, CircleIcon } from '@phosphor-icons/react'
import { useRef, useState } from 'react'

import type { StoredRoute } from '@/api/savedRoutes'
import { markVisited, type Problem } from '@/api/visits'
import { useTexts } from '@/i18n'

import { Refusal } from './VisitDialogs'

interface VisitedButtonProps {
  route: StoredRoute
  placeId: number
  name: string
  visited: boolean
  disabled: boolean
  onChange: (placeId: number, visited: boolean) => void
  reload: () => void
}

/**
 * "Visited" on a stop: the traveler ticks it off during the trip. A tap counts after the API's
 * answer, so the page never shows a mark that is not stored. Implements FR-81.
 */
export function VisitedButton(props: VisitedButtonProps) {
  const { route, placeId, name, visited, disabled, onChange, reload } = props
  const t = useTexts()
  const inFlight = useRef(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<Problem>()

  async function toggle() {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setProblem(undefined)
    const result = await markVisited(route, placeId, !visited)
    inFlight.current = false
    setBusy(false)
    if (result.ok) onChange(placeId, !visited)
    else setProblem(result)
  }

  const Icon = visited ? CheckCircleIcon : CircleIcon
  return (
    <>
      <button
        type="button"
        className="inline-link visited-toggle"
        aria-pressed={visited}
        aria-busy={busy}
        aria-label={t.route.visitedNamed(name)}
        disabled={disabled}
        onClick={toggle}
      >
        <Icon size={20} weight={visited ? 'fill' : 'regular'} aria-hidden="true" />
        {t.route.visited}
      </button>
      {problem && <Refusal error={problem} reload={reload} />}
    </>
  )
}

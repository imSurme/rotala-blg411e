import {
  BankIcon,
  BinocularsIcon,
  CastleTurretIcon,
  ColumnsIcon,
  MosqueIcon,
  StorefrontIcon,
  TicketIcon,
  TreeIcon,
  type Icon,
} from '@phosphor-icons/react'

import type { Interest } from './types'

/** Phosphor icon for each place category, shown on the interest pills. */
const INTEREST_ICONS: Record<Interest, Icon> = {
  museum: BankIcon,
  palace: CastleTurretIcon,
  historic: ColumnsIcon,
  place_of_worship: MosqueIcon,
  viewpoint: BinocularsIcon,
  park: TreeIcon,
  market: StorefrontIcon,
  attraction: TicketIcon,
}

export function InterestIcon({ interest }: { interest: Interest }) {
  const Component = INTEREST_ICONS[interest]
  return <Component className="icon" size={22} weight="light" aria-hidden="true" />
}

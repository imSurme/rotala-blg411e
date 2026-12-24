import { DailyUsage } from './DailyUsage'
import { DataPrivacy } from './DataPrivacy'
import { MyReviews } from './MyReviews'
import { SavedPlaces } from './SavedPlaces'
import { TripSummary } from './TripSummary'

interface AccountSectionsProps {
  onOpenRoute: (id: string) => void
  onPlanTrip: () => void
}

/** The sections of UI-08 between "Log out" and the account's deletion (CR-19). */
export function AccountSections({ onOpenRoute, onPlanTrip }: AccountSectionsProps) {
  return (
    <>
      <TripSummary onOpen={onOpenRoute} onPlanTrip={onPlanTrip} />
      <DailyUsage />
      <SavedPlaces />
      <MyReviews />
      <DataPrivacy />
    </>
  )
}

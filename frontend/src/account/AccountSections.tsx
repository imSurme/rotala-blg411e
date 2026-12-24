import type { Preferences } from '@/api/accountData'

import { DailyUsage } from './DailyUsage'
import { DataPrivacy } from './DataPrivacy'
import { MyReviews } from './MyReviews'
import { PasswordForm } from './PasswordForm'
import { PreferencesForm } from './PreferencesForm'
import { SavedPlaces } from './SavedPlaces'
import { TripSummary } from './TripSummary'

interface AccountSectionsProps {
  /** The account the page shows. */
  owner: string
  onOpenRoute: (id: string) => void
  onPlanTrip: () => void
  /** The trip form starts with the saved preferences. */
  onPreferences: (preferences: Preferences) => void
}

/** The sections of UI-08 between "Log out" and the account's deletion (CR-19). */
export function AccountSections({
  owner,
  onOpenRoute,
  onPlanTrip,
  onPreferences,
}: AccountSectionsProps) {
  return (
    <>
      <TripSummary onOpen={onOpenRoute} onPlanTrip={onPlanTrip} />
      <DailyUsage />
      <PreferencesForm onSaved={onPreferences} />
      <SavedPlaces />
      <MyReviews />
      <PasswordForm owner={owner} />
      <DataPrivacy />
    </>
  )
}

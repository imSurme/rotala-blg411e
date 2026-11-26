import { submitTripRequest } from '@/api/trips'
import { TripForm } from '@/trip/TripForm'
import type { TripRequest } from '@/trip/types'

// The access token comes from the login page (WBS-2.3); until it is built, the API answers 401
// and the form asks the traveler to log in.
const getAccessToken = () => null

const planTrip = (request: TripRequest) => submitTripRequest(request, getAccessToken)

export default function App() {
  return (
    <>
      <header className="topbar">
        <a className="wordmark" href="/" aria-label="Rotala home">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <circle cx="7" cy="24" r="3.5" />
            <circle cx="25" cy="8" r="3.5" />
            <path d="M7 20.5V17a6 6 0 0 1 6-6h6a6 6 0 0 0 6-6" />
          </svg>
          rotala
        </a>
      </header>
      <main className="page">
        <div className="intro">
          <h1>Plan your days in Istanbul</h1>
          <p>
            Tell us when you are coming, what you can spend and what you enjoy. Rotala builds a
            day-by-day route from real places, with their opening hours and ticket prices.
          </p>
        </div>
        <TripForm onSubmit={planTrip} />
      </main>
    </>
  )
}

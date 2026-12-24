/**
 * The shape of a page while its data is on the way, so the page does not look empty or broken
 * (NFR-17). For the eye only: the status text beside it tells screen readers what is loading.
 */
const bars = (n: number, className: string) =>
  Array.from({ length: n }, (_, i) => <i key={i} className={className} />)

/** The cards of "My routes" (UI-07). */
export function RoutesSkeleton() {
  return (
    <div className="skeleton skeleton-routes" aria-hidden="true">
      {[0, 1, 2].map((card) => (
        <div key={card} className="skeleton-card">
          <i className="skeleton-cover" />
          {bars(2, 'skeleton-line')}
        </div>
      ))}
    </div>
  )
}

/** The route view (UI-03): its head, totals and stops, and the map. */
export function RouteSkeleton() {
  return (
    <div className="skeleton skeleton-route" aria-hidden="true">
      <div className="skeleton-info">
        <div className="skeleton-head">
          <i className="skeleton-thumb" />
          <i className="skeleton-title" />
        </div>
        <i className="skeleton-tabs" />
        {bars(4, 'skeleton-stop')}
      </div>
      <i className="skeleton-map" />
    </div>
  )
}

# Admission pricing (R16, #176 and #167)

The backend implements the Product Owner's 17–20 December pricing decisions and the paid combined
tickets agreed on #167. CR-07 tracks the Requirements Specification and SC-09 wording.
`PRODUCTION_CATALOG` (`backend/app/route_engine/admission_catalog.py`) holds the two shared-ticket
rules and the live-verified (`2026-12-22`, Q-96) `MuseumPass İstanbul` (`105 EUR`, 5 calendar days,
9 active DB venues), `MüzeKart` (`300 TRY`, 1 year, 7 mandatory DÖSİMM venues + 9 optional full
venues + 8 verified exclusions), and Maiden's Tower `110 TRY` boat-transfer extra (verified for
citizens; `status="unverified"` for foreign visitors).
`ADMISSION_PRICING_ENABLED` stays `false` by default until frontend display and staging
Render timing are complete.
[CR-07 (FR-70)](https://github.com/imSurme/rotala-blg411e/issues/231)
· [PO review](https://github.com/imSurme/rotala-blg411e/pull/221#pullrequestreview-6423139452)
· [#176](https://github.com/imSurme/rotala-blg411e/issues/176)
· [#167](https://github.com/imSurme/rotala-blg411e/issues/167)

## Calculation and storage

1. Pricing reads the completed timetable and the BR-01 fee quote for the traveler. The
   single-ticket option applies a paid Topkapı ticket to Hagia Irene on the same trip day
   and a paid Dolmabahçe ticket to the Painting Museum anywhere in the route. The card option
   starts at its own first card entry. The Painting Museum can start the card when it comes
   before Dolmabahçe and the card covers both. A combined ticket purchased in the card option
   can still waive its dependent visit.
2. MuseumPass İstanbul (`museum_pass_istanbul`) expires at the start of day 6 in Istanbul time.
   MüzeKart's one-year validity spans the supported trip length. Charge the purchase on the
   itinerary day of its first card entry. The venue's verified latest entry minute is
   inclusive. Night Museology arrivals from 19:00 onward and visits after the entry cutoff
   retain their single ticket and contribute no saving. An arrival after midnight belongs to the
   trip day that it ends, so it counts as a night arrival. A confirmed card-only visit without
   eligible admission or a priced card stays in the itinerary with an unknown admission. Only
   that visit makes the total "at least" (FR-35). The other visits are still compared as in
   point 3. With two museums of 1,100 TL and 1,000 TL, a 300 TL card and a late card-only visit,
   the route buys the card and shows at least 300 TL for admissions instead of at least 2,100 TL.
   Repair puts fewer violations before a known price (FR-40 before FR-35, PO and Mustafa on
   [#221](https://github.com/imSurme/rotala-blg411e/pull/221), 20 December):
   - A step for the budget never makes a card-only visit unpriced and never adds a visit or a
     charge with an unknown price, because the total would only look smaller.
   - A CR-12 meal move must fix at least one late meal and preserve all visits. The move and its
     final ordering must introduce neither a new violation nor a newly unknown charge.
   - A step for a closed visit or a long day, and the reordering of a day, may make a card-only
     visit late when that ends the violation. The visit then has an unknown admission, and the
     route gets "budget check incomplete" or "budget exceeded".
   - A budget excess that disappears only because a price became unknown still counts as a
     violation when a route is compared with the one it was made from, also for an LLM
     correction. When the required places and violations are equal, keeping known effective
     admission and extra-charge prices takes priority over improving meal times or travel.
     Meal times take priority over travel. Reorder days independently when that fixes as many
     violations as the joint order and the joint order would lose a price that the independent
     orders keep.
3. Optional comparison requires two covered visits and a positive verified ticket subtotal.
   Equal prices choose single tickets. The engine compares the relevant verified amounts,
   including the cost of any lost shared ticket. A genuinely card-only visit that the card opens
   requires one card without a comparison. When every card-only visit is late or at night, the
   card is optional for the other visits and the comparison decides. Basilica Cistern has a
   verified `2,250 TRY` citizen single-ticket option (`yerebatansarnici.gov.tr`) and belongs in
   ordinary comparison.
   Unresolved coverage leaves the original admission price in the budget and contributes no
   saving.
4. Catalog extras use independent quotes. Set `included_in_original_fee` only when verified data
   identifies that component in the original quote. The engine leaves the quoted amount intact,
   deducts that component from effective admission, and charges the component once in either
   option. The Maiden's Tower boat transfer is payable in both options. It contributes no
   saving. Kept visits retain their quoted fees and extras, including their classification.
   Legacy routes supplied a stored TRY amount and flags without an itemized breakdown. Edits
   retain that amount without adding today's extras. When the catalog identifies a separate
   charge and the old quote cannot establish the split, card eligibility is withheld for that
   visit until its admission and extra can be distinguished without changing its stored price.
5. Migration `0006` adds nullable `routes.admission_pricing` and checks that populated JSONB is
   an object. The backend checks the snapshot's visits, day and overall totals, and card
   allocation against the itinerary at the read and write boundary. Writes store the snapshot
   with stops and totals in the same transaction. Save, rename and reopen retain the stored
   numbers. An edit retains a still-used card's price and FX rate. Later reselection takes the
   current verified quote.

On six- and seven-day MuseumPass trips, the engine considers a five-calendar-day window from
the first actual card scan on each eligible Istanbul date. A visit using a paid shared-ticket
waiver is not a scan. If the card can open a card-only visit, candidate windows must cover one
or more of those visits. The engine first maximizes the number covered.

An unknown admission makes the cost of a window a lower bound (FR-35), so it never counts as a
cheaper one. With equal card-only coverage, the engine prefers the window that leaves fewer
visits on the whole route with an unknown admission, then the lowest known itinerary admission
cost, then the earliest start day. An unpriced ticket restored by a lost shared-ticket waiver
counts as unknown too. A window can still leave more unknown admissions when that is necessary
to cover more card-only visits.
[PO review on #233](https://github.com/imSurme/rotala-blg411e/pull/233#pullrequestreview-6449868528)

The optional card still needs a verified saving under point 3. A window with one comes before
any window without one. When no window has one, single tickets stay selected and the comparison
shown is the best window by the same ranking, not always the first one. Visits outside the chosen window
keep their applicable single-ticket or shared-ticket prices. The card is charged on the selected
itinerary day through `purchase.charge_day`, and a card-only visit outside the window remains an
unknown admission. The first actual scan still starts the card on trips of up to five days
and for annual MüzeKart. [Option B approval on #176](https://github.com/imSurme/rotala-blg411e/issues/176#issuecomment-7887729508)

With a 300 TL test card and single tickets of 10 TL on day 1 and 1,100 TL and 1,000 TL on day 7,
the card starts on day 7 and admissions total 310 TL. With a 100 TL ticket on day 1 and two
card-only visits on days 4 and 7, the card starts on day 4 and admissions total 400 TL with both
card-only visits priced. With an unknown fee and two 500 TL tickets on day 1 and two 510 TL
tickets on day 7, the card starts on day 1 and admissions total 1,320 TL. Starting on day 7
would give "at least 1,300 TL".

## Repair time

Repair checks many routes before its deadline (BR-12). It quotes each place once per repair, and
proposes extra changes only for visits that the card or a shared ticket can affect. A check with
pricing still takes about two to three times as long as one without it, so a long route can keep
more violations at the deadline. Time a 7-day repair on the deployment before enabling pricing.

## Fees in the route prompt

The prompt gives the LLM one fee per candidate (`fee_try`, FR-24) and asks it to keep their sum
within the entry budget. When the route is priced with cards, `engine_fees` sends at most the
card's price for a place that the traveler's card opens. Otherwise the LLM would avoid the Basilica
Cistern for citizens: in the verified list of 22 December the ticket costs 2,250 TL, but a 300 TL
MüzeKart opens it.

- The cap needs a priced card and confirmed coverage. A card-only place gets it on its own. A
  `full` place gets it when its ticket price is verified and the card opens a second candidate that
  is not free, because the engine compares the card only then.
- Unknown fees stay unknown. A partly covered place keeps its ticket price and does not count as
  the second place. A place with a separate charge (the boat to Maiden's Tower) keeps its ticket
  price too, but it counts as the second place unless that charge is its whole fee.
- A route that already has card prices keeps the cap when `ADMISSION_PRICING_ENABLED` is turned
  off, because its later edits are still priced with cards.
- The LLM only chooses places. The engine still prices the route with the real tickets and decides
  about the card, so the cap never reaches a stored cost.
- The cap is an estimate. Two covered places count as two card prices in the LLM's sum, although
  the card is paid once. If the LLM chooses the Cistern as the only covered place, the route costs
  2,250 TL, and the budget check and the repair use that amount.

## Frontend contract

- Read `route.admission_pricing` on `StoredRoute` from generation, reopening, save, rename and
  manual changes. For an applied text edit, read `response.route.route.admission_pricing`. An
  unchanged or rejected text edit leaves the displayed route in place and returns the ordinary
  status-specific response.
- Match pricing visits to stops by `place_id`. Show `effective_admission_try` and itemize
  `additional_charges`. The optional `included_in_original_fee` marker describes the original
  quote. The listed extra is already excluded from effective admission. The original planned
  fee still comes from `cost_try` or the visit-detail endpoint's `planned_cost_try`.
- Show one separate purchase line on `purchase.charge_day`. Use the snapshot's `days[].total`
  and `total` with `complete` to render exact or lower-bound costs. Use `days[].transport_try`
  for the explicit transport estimate. A missing snapshot uses the legacy route totals.
- Use `explanation.code` and `explanation.card_code` to choose the string and card name in
  frontend i18n. Use the structured TRY amounts as parameters. Give the card's official source
  and date from `purchase.quote.source` or `comparison.card_quote.source`. Compare on
  `verified_single_tickets_try` and `verified_card_option_try` and show a saving only when
  `verified_saving_try` has a value. Monetary amounts serialize as Decimal strings.
- `mandatory: true` means that the route has a card-only visit. It can come with a `comparison`
  and the codes `card_cheaper` or `single_tickets` when that visit is too late for the card. Show
  the visit with `requires_card: true` and no `effective_admission_try` as "unknown", and the
  total as "at least" because `total.complete` is `false`.

### Example explanation payloads with test tariffs

A card wins the comparison.

```json
{
  "code": "card_cheaper",
  "card_code": "fixture",
  "card_price_try": "2000.00",
  "verified_single_tickets_try": "2400.00",
  "verified_card_option_try": "2000.00",
  "verified_saving_try": "400.00"
}
```

A required card cannot be priced for the itinerary, or the only card-only visits are too late for
the card and there is nothing else to compare. The accompanying snapshot has `purchase: null`,
`mandatory: true`, and `total.complete: false`.

```json
{
  "code": "mandatory_card_unpriced",
  "card_code": "fixture",
  "card_price_try": null,
  "verified_single_tickets_try": null,
  "verified_card_option_try": null,
  "verified_saving_try": null
}
```

## Deployment and rollback

1. Keep `ADMISSION_PRICING_ENABLED` disabled and apply the additive migration. Legacy rows keep
   SQL `NULL` and their existing API shape. Confirm all older route readers and writers have
   drained before allowing snapshot writes.
2. Verified coverage, entry cutoffs, and tariff reconciliations (`#176`, Q-96) are integrated into
   `PRODUCTION_CATALOG` and `data/manual/verified_places.json`. Coordinate localized pricing
   display with Hikmet and staging seven-day repair timing before enabling
   `ADMISSION_PRICING_ENABLED`. #220's meal suggestions stay presentation-only.
3. Disable new snapshots to pause rollout and keep a snapshot-aware build serving priced routes.
   The previous image's startup runs Alembic before starting the API. Once revision `0006` is
   applied, that image cannot restart against the database because it lacks the migration file.
   The downgrade takes a table lock and refuses to drop populated snapshots.
   Preserve the full route and snapshot data in any controlled data conversion. An environment
   that already ran the earlier pre-merge `0006` must be checked for the constraint and any
   pre-release snapshots before activation. Alembic will not rerun a revision with the same ID.
   Preserve and convert any experimental snapshots that stored English and Turkish explanation
   sentences before serving them with the structured V1 contract.

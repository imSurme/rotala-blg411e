# Admission pricing (R16, #176 and #167)

The backend implements the PO’s 17–18 December pricing decisions on #176 and the paid combined
tickets agreed on #167. CR-07 awaits its formal record. The runtime catalog contains the two
paid shared-ticket rules. Card purchases and card comparisons are exercised with explicit test
catalogs. Venue coverage, card policy and extra charges require verified inputs before release.
See [#176 and its decisions](https://github.com/imSurme/rotala-blg411e/issues/176) and
[#167 and the two shared tickets](https://github.com/imSurme/rotala-blg411e/issues/167).

## Calculation and storage

1. The route engine builds the timetable. The cost adapter selects the BR-01 fee row for the
   visitor type and makes an Istanbul timestamp from the arrival minute. The adapter carries the
   exact prior snapshot quote for a kept visit. A pre-snapshot visit keeps its stored TRY amount
   and flags, with unpublished evidence unless it already carried a source in a snapshot.
2. The pricing engine resolves single tickets and shared tickets, then evaluates the applicable
   card using confirmed OSM identities, dated coverage evidence, explicit cutoff and validity
   policies, and the card's quote. It compares the eligible verified single-ticket subtotal with
   the verified card option, including the verified cost of any lost shared-ticket entitlement.
   It requires two eligible visits for an optional comparison and at least one positive verified
   fee for a comparison in money. Equal prices select tickets. A confirmed card-only visit
   triggers one purchase when the card can serve it and a verified quote is available.
3. Additional charges have independent visitor-specific quotes. Supply them separately from
   the admission tariff. Where the existing place fee is really a transfer fee, update the
   tariff data and review retained quotes before enabling its card coverage. Preserve the
   originally quoted amount and count it once as an independently payable charge.
   Unknown charges leave a lower bound. A covered unknown admission can become known zero while
   its original quote stays intact.
4. The validator, budget warnings and repair use the same result. Repair evaluates each proposed
   move, replacement or removal by validating its full timeline and total. The card is charged
   once on the first covered day. Transport and meals are explicitly itemized by day.
5. Migration `0006` adds `routes.admission_pricing`. Generation and itinerary edits write it
   in the same transaction as stops and totals under the existing route-version checks. Save,
   rename and reopen use the stored numbers. An edit retains the used card's quote and exchange
   rate if the same card still wins. Choosing it again after dropping it takes the current quote.

## API and frontend integration

- Generation, reopen, save, rename and manual edits return `StoredRoute`. Read
  `route.admission_pricing` within that response. Applied text edits wrap `StoredRoute` at
  `response.route`, so the path is `response.route.route.admission_pricing`.
- Unchanged and rejected text edits include the existing snapshot at `response.admission_pricing`
  when present. Legacy response bodies may omit this field. Auth, stale-version and validation
  errors keep their existing API shapes.
- A missing or null route snapshot means the legacy totals apply. With a snapshot, match
  `visits` to stop `place_id`. Use `effective_admission_try` for the visit's admission line,
  `additional_charges` for separate payable items, and `shared_ticket_parent_place_id` for a
  paid combined ticket. `stop.cost_try` and the visit-detail endpoint's `planned_cost_try`
  still represent the original planned fee. Show an unknown effective amount as unknown.
- Show a separate card line from `purchase` on `charge_day`. Use `days[].transport_try` and
  `days[].total` for the day summary, and `total` for the route summary. A false `complete`
  marks `known_try` as a lower bound. The outer `day_totals` and `transport_try` use the same
  snapshot amounts. TRY amounts are JSON Decimal strings. Use the server's computed totals.
- For an optional comparison, use `comparison.card_quote` for the face price, currency, planned
  FX rate, price in TRY and official source. `comparison.window` contains the proposed validity
  and covered visit IDs even when single tickets win. The comparison subtotal is the verified
  amount affected by the choice. The route budget also includes other known charges. Show a
  saving only when `verified_saving_try` is present. A mandatory purchase has no comparison.
  Use `explanation.en` or `explanation.tr` and link the source URL next to the tariff date.

### Response examples with test tariffs

Excerpt from a generated `StoredRoute.route`. Three published tickets at 900, 800 and 700 TRY
are compared with a card at 2,000 TRY. The day also has 850 TRY of meals and 200 TRY of transport.

```json
{
  "total_cost_try": "3050.00",
  "admission_pricing": {
    "version": 1,
    "visitor_type": "foreign",
    "selected_option": "card",
    "mandatory": false,
    "comparison": {
      "verified_single_tickets_try": "2400.00",
      "verified_card_option_try": "2000.00",
      "verified_saving_try": "400.00"
    },
    "purchase": {
      "quote": {
        "code": "fixture",
        "visitor_type": "foreign",
        "amount": "2000.00",
        "currency": "TRY",
        "price_try": "2000.00",
        "eur_try_rate": "40",
        "source": {"source_url": "https://example.test/tariffs", "checked_at": "2026-12-19"}
      },
      "charge_day": 1,
      "valid_from": "2026-12-20T09:00:00+03:00",
      "valid_until": "2026-12-25T00:00:00+03:00",
      "inclusive_end": false,
      "covered_place_ids": [101, 102, 103]
    },
    "days": [{
      "day_number": 1,
      "transport_try": "200.00",
      "meal_try": "850.00",
      "card_charge_try": "2000.00",
      "total": {"known_try": "3050.00", "complete": true}
    }],
    "total": {"known_try": "3050.00", "complete": true}
  }
}
```

Excerpt from an unchanged text edit with an unpriced mandatory admission.

```json
{
  "status": "unchanged",
  "notices": [],
  "admission_pricing": {
    "version": 1,
    "visitor_type": "citizen",
    "selected_option": "single_tickets",
    "mandatory": true,
    "comparison": null,
    "purchase": null,
    "total": {"known_try": "1050.00", "complete": false},
    "explanation": {
      "code": "mandatory_card_unpriced",
      "en": "Some visits require the museum card. Its cost is unknown for this plan.",
      "tr": "Bazı ziyaretler için müze kartı gerekli. Bu planda kartın maliyeti bilinmiyor."
    }
  }
}
```

The generated OpenAPI and TypeScript definitions include all required fields, including
`comparison.card_quote`, `comparison.window` and the original and effective visit amounts.

## Deployment and rollback

1. Apply additive migration `0006` with new snapshots disabled. The previous app version can
   continue using rows whose snapshot is SQL `NULL`. Deploy the snapshot-aware backend with
   `ADMISSION_PRICING_ENABLED` off. Verify all Render instances that can read or write routes
   are running compatible code and old instances and in-flight requests have drained.
2. Integrate the frontend contract. The current UI expects stop prices to add to the day's total.
   Enable new snapshots after the UI can display effective admissions and a separate card line.
   The approved #167 rules can run with the current empty card catalog. Add verified card data
   after the PO and Deniz record the decisions below.
3. To halt rollout, turn off `ADMISSION_PRICING_ENABLED`. Existing populated routes still use
   admission pricing on edit and reopen. Keep the column and use a snapshot-aware build with
   the matching catalog. An old binary reads original fees as charged fees and can derive
   incorrect transport or overwrite the plan while leaving a stale snapshot. Following
   activation, any return to an old binary requires a controlled data migration for populated
   routes or isolation of those routes from the old binary.
4. The downgrade takes a table lock and refuses to drop the column while snapshots are
   populated. Use a forward fix in production. Preserve the snapshots and their associated
   route plans before considering an explicit data conversion.

## Decisions still needed

- MuseumPass İstanbul coverage for Topkapı, the Harem and Hagia Irene, including partial tickets.
- MuseumPass five-day validity semantics and boundary, and venue-specific and night entry cutoffs.
- Basilica Cistern admission and any exception to the two-visit comparison threshold for the
  available full-price citizen ticket.
- Conflicting MüzeKart coverage and the exact official source for each enabled visitor tariff.
- Mandatory extras and fee splits, especially the Maiden’s Tower ferry. Charge the transfer
  independently after the data classifies it separately and the PO confirms how to present it.

PR #208 changes the timeline and ordering inputs. Keep its timing when integrating and exercise
the eligibility boundary tests again. PR #219 adds a separate transit read and PR #220 adds a
meal suggestion at presentation time. Their API changes can compose with this snapshot. Regenerate
the OpenAPI and TypeScript files after each integration that changes the shared API schema.


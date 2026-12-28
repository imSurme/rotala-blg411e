# End-to-end smoke tests (WBS-10.2, #103)

Playwright tests of the main flow in a real browser, at NFR-19's three sizes in Chromium (360 × 800,
1366 × 768 and 1920 × 1080) and at 1366 × 768 in Firefox and WebKit (NFR-21), with an axe accessibility check and a horizontal-scrolling check on
each visited page (NFR-19, NFR-20).

## Run

```bash
docker compose up -d --build                     # the database and the API on port 8000
cd frontend
npx playwright install chromium firefox webkit   # once
npm run e2e                                      # starts Vite on 5173 unless it already runs
npm run e2e -- --project=phone-360 --project=desktop-1366 --project=desktop-1920   # Chromium only
```

Each test registers its own account through the API and deletes it at the end (FR-17), so no
seed data is needed, the runs do not depend on each other, and a run against a shared database
leaves no accounts behind. A failed test keeps a trace in `tests/e2e/.results/`
(`npx playwright show-trace <path>`); the HTML report is in `tests/e2e/.report/`. Both are ignored
by git. Adding the run to CI is a separate step (Celil, `.github/workflows/`).

## What is checked

| File | Checks |
|---|---|
| `smoke.spec.ts` | Log in, submit a valid trip request with the token (201 with a draft, or 503 with the API's message while no route can be planned, as without LLM keys); past date and no interest are named and the values stay (SC-05, FR-19, FR-20); a budget with a thousands separator is refused before sending (FR-18). axe on the login page, the registration page with the privacy notice, the trip form, and the trip form with field errors. |
| `history.spec.ts` | The browser's Back and Forward between the form, My routes and a route (#274): the typed trip stays, each page opens at its top, two quick presses add no entry, the address stays the same. |
| `visited.spec.ts` | A visit marked as visited (FR-81) with fixed API answers: the tick on the row and on the pin, still there after a reload of the route, no wider page, axe. |
| `keyboard.spec.ts` | The login and the trip form with the keyboard only: each control is reached with Tab in reading order, and every stop on the way matches `:focus-visible` and looks different from the same element without the focus (an outline, ring or border on it or on its card); radios move with the arrow keys, checkboxes toggle with Space, the forms are sent with Enter, and both empty fields are named. A second test goes through the main flow with the keyboard only, against the real API as `real_api.spec.ts` (see below): plan, move a visit, change the route with a sentence, save and reopen. |
| `journey.spec.ts` | The route view with fixed API answers: plan, move, details, save and reopen; a removal with and without motion; seven days, keyboard markers, the phone's list and the place search. |
| `glass.spec.ts` | The Liquid Glass controls: the lens, the plan button, the cover, focus after a dialog and the phone's sheet. |
| `language.spec.ts` | Every page in Turkish (#175): the typed values stay after the switch, the choice outlives a reload, the page's `lang`, the checks of each page, and no label wider than its button. |
| `web_security.spec.ts` | A place name, an explanation, an address and a title with a script are shown as plain text and nothing runs; a `javascript:` website is no link (NFR-12). |
| `layout.spec.ts` | What only a real browser can measure (#274): a long accommodation name does not widen the page and the preferences scroll in one row on a phone; the budget message is under its field; the language buttons are at least 32 px. |
| `real_api.spec.ts` | The whole flow against the real API and database; see below. |
| `helpers.ts` | A new account per test, deleted afterwards; Istanbul dates; the login, which waits for the trip form or My routes; and the checks of each page: no *serious* or *critical* axe violation of WCAG 2.2 A/AA, with `color-contrast` (4.5:1) and `target-size` (24 × 24 px) required to have run; nodes whose contrast axe could not decide are listed as annotations in the HTML report; no horizontal scrolling (`scrollWidth <= clientWidth`). |

`npm run typecheck` in `frontend/` also type-checks these files and `playwright.config.ts`.

## The whole flow against the real API

`real_api.spec.ts` plans a trip, moves a visit, edits with sentences (a question and its answer, a
request that changes nothing, an unsupported one, an unknown place, a stale version with Reload, an undo),
saves, reloads the page, reopens the route and reads its explanations in Turkish (FR-24, FR-27, FR-44 to FR-48, FR-51, FR-59, FR-60, FR-63).
The API, the database and the places are the real ones; `api_with_scripted_llm.py` replaces only
the LLM's answers and leaves out the routing service, so the run is free and repeatable. It drops,
creates and loads its own database, `rotala_e2e_test`, and needs port 8000, so stop the `api`
container first. Without `E2E_SCRIPTED_API` this test and the keyboard test of the main flow are skipped.

```bash
docker compose up -d db
uv run python tests/e2e/api_with_scripted_llm.py    # from the repository root, in its own terminal
cd frontend
E2E_SCRIPTED_API=1 npm run e2e
```

`VITE_CONTROLS=plain npm run e2e` runs the same pages with native controls instead of Liquid Glass
(#168); `glass.spec.ts` is skipped then.

## Keyboard walk-through (record, 8 Dec 2026; the main flow added on 26 Dec)

`keyboard.spec.ts` asserts this order, one target after the other: E-mail address, Password, then
on the trip form Start date, Fewer days, Number of days, More days, Budget, Budget level, Pace,
Visitor type, Museums, Plan my trip. Between two targets every Tab stop is checked for a visible
focus, so the parts of the date field and the interests before Museums are crossed too, but their
order among themselves is not asserted. Run in Playwright's headless Chromium against the API of
`docker compose up`, at the three sizes.

| Step | Result |
|---|---|
| Tab to "E-mail address", "Password", Enter | Logged in; the trip form or My routes opens (#106), and "Plan a trip" in the header leads on |
| Tab through the trip form | The order above |
| Radios | One Tab stop per group; the arrows change the choice; the card shows the focus ring, also on the visitor type that is checked from the start |
| Interests | Each checkbox is a Tab stop; Space toggles it; the pill shows the focus ring |
| Enter on "Plan my trip" with empty fields | The start date and the number of days are named; the entered values stay |
| Main flow (26 Dec, `v1.0.0`) | A trip planned, a visit moved, the route changed with a sentence, saved and reopened. Every stop shows its focus, except the wide invisible line over a path of the map, where only Chromium stops; the list has a button for the same way |

**Not checked by axe or the tests. These are still to be checked by hand:**

- [ ] **The calendar button inside the native date field.** The browser draws its focus ring itself, so scripts cannot read it. Check it in Chrome, Safari and Firefox.
- [ ] **Status messages.** "Planning your route…" is a `role="status"` live region, and a refusal is a `role="alert"`. Check with a screen reader (VoiceOver or NVDA) that they are announced.
- [ ] **Focus after a refused request.** Only the budget format error moves the focus to its field. After an API refusal the focus stays on the button, and the messages are linked to their fields (`aria-describedby`). Decide whether to move the focus to the first invalid field there too.
